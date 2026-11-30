"""Conferência do saldo do banco com o caixa (RF33, RN10, RNF14).

Esperado = saldo do fechamento anterior + entradas - saídas do período. Os saldos são de fim do
dia, então o período começa no dia seguinte ao do fechamento anterior e vai até o dia do
fechamento, inclusive. Os testes rodam "em 15 de dezembro de 2026".
"""

from datetime import date, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import event

from app.core import conferencia as nucleo
from app.core.acesso import PERFIS_DO_FINANCEIRO
from app.core.saldo import Movimento, Parcela
from app.db.session import engine
from app.models import Perfil
from tests import test_cobrancas as cobrancas
from tests.test_caixa import (
    MOTIVO,
    cobranca_paga,
    hoje_fixo,  # noqa: F401 (fixture: todos os testes rodam em 15/12/2026)
    lancar_despesa,
    lancar_receita,
    mensalidade_paga,
)


def conferencia(cliente) -> dict:
    resposta = cliente.get("/api/conferencia-bancaria")
    assert resposta.status_code == 200, resposta.text
    return resposta.json()


def contas(cliente) -> dict[str, int]:
    lista = cliente.get("/api/contas-bancarias", params={"situacao": "todos"}).json()
    return {"principal": lista[0]["id"], "mensalidades": lista[1]["id"]}


def informar(cliente, conta: str, data: str, valor: str) -> dict:
    resposta = cliente.post(
        "/api/saldos-bancarios",
        json={"conta_id": contas(cliente)[conta], "data_saldo": data, "valor": valor},
    )
    assert resposta.status_code == 201, resposta.text
    return resposta.json()


def fechar(cliente, data: str, principal: str, mensalidades: str) -> None:
    """Informa o saldo das duas contas na mesma data."""
    informar(cliente, "principal", data, principal)
    informar(cliente, "mensalidades", data, mensalidades)


def fechamentos(cliente) -> list[dict]:
    return conferencia(cliente)["fechamentos"]


def resumo_de(fechamento: dict) -> tuple:
    return (
        fechamento["data"],
        fechamento["saldo_total"],
        fechamento["esperado"],
        fechamento["diferenca"],
        fechamento["situacao"],
    )


@pytest.fixture
def cenario(api, matricula, novo_aluno):
    """O fechamento de 30/11 e o de 10/12, com lançamentos dentro e fora do período.

    Fora do período (não contam no fechamento de 10/12): despesa de 300,00 em 30/11 (já está no
    saldo de 30/11) e receita de 999,00 em 11/12 (é do fechamento seguinte).
    Dentro: receita 1.000,50 (02/12), despesa 89,90 (05/12), mensalidade 150,00 (07/12) e
    receita 50,00 (10/12, o próprio dia do fechamento): entradas 1.200,50, saídas 89,90, saldo
    1.110,60.
    """
    fechar(api, "2026-11-30", "10000.00", "2000.00")
    lancar_despesa(api, valor="300.00", data="2026-11-30")
    lancar_receita(api, valor="1000.50", data="2026-12-02")
    lancar_despesa(api, valor="89.90", data="2026-12-05")
    mensalidade_paga(api, matricula, "Ana Lima", competencia="2026-12", data="2026-12-07")
    lancar_receita(api, valor="50.00", data="2026-12-10")
    lancar_receita(api, valor="999.00", data="2026-12-11")


# ---------- Sem fechamento ainda ----------


def test_sem_nenhum_saldo_a_conferencia_vem_vazia(api):
    dados = conferencia(api)

    assert dados["fechamentos"] == []
    assert dados["aguardando"] == []
    assert [c["nome"] for c in dados["contas"]] == ["Conta principal", "Conta de mensalidades"]


def test_so_as_contas_ativas_aparecem(api):
    inativa = api.post(
        "/api/contas-bancarias", json={"nome": "Conta antiga", "ativo": False}
    ).json()

    assert inativa["id"] not in [c["id"] for c in conferencia(api)["contas"]]


def test_com_uma_conta_so_ainda_nao_ha_fechamento_e_a_outra_esta_faltando(api):
    informar(api, "principal", "2026-11-30", "10000.00")

    dados = conferencia(api)

    assert dados["fechamentos"] == []
    [esperando] = dados["aguardando"]
    assert esperando["data"] == "2026-11-30"
    assert [(s["conta"], s["valor"]) for s in esperando["informadas"]] == [
        ("Conta principal", "10000.00")
    ]
    assert [c["nome"] for c in esperando["faltam"]] == ["Conta de mensalidades"]


def test_quando_a_outra_conta_informa_nasce_o_primeiro_fechamento(api):
    informar(api, "principal", "2026-11-30", "10000.00")
    informar(api, "mensalidades", "2026-11-30", "2000.00")

    dados = conferencia(api)

    assert dados["aguardando"] == []
    [primeiro] = dados["fechamentos"]
    assert primeiro["situacao"] == "primeiro"
    assert primeiro["saldo_total"] == "12000.00"
    assert [(c["conta"], c["valor"]) for c in primeiro["contas"]] == [
        ("Conta principal", "10000.00"),
        ("Conta de mensalidades", "2000.00"),
    ]
    for campo in ("anterior_data", "anterior_total", "movimento", "esperado", "diferenca"):
        assert primeiro[campo] is None


def test_o_primeiro_fechamento_nao_compara_com_o_caixa(api):
    lancar_despesa(api, valor="500.00", data="2026-11-20")

    fechar(api, "2026-11-30", "10000.00", "2000.00")

    assert fechamentos(api)[0]["diferenca"] is None


# ---------- O fechamento seguinte compara com o caixa ----------


def test_o_segundo_fechamento_confere_quando_o_banco_bate_com_o_sistema(api, cenario):
    fechar(api, "2026-12-10", "11110.60", "2000.00")

    [segundo, primeiro] = fechamentos(api)

    assert primeiro["situacao"] == "primeiro"
    assert segundo["situacao"] == "confere"
    assert segundo["anterior_data"] == "2026-11-30"
    assert segundo["anterior_total"] == "12000.00"
    assert segundo["esperado"] == "13110.60"
    assert segundo["saldo_total"] == "13110.60"
    assert segundo["diferenca"] == "0.00"


def test_o_movimento_do_periodo_so_tem_o_que_aconteceu_depois_do_fechamento_anterior(api, cenario):
    fechar(api, "2026-12-10", "11110.60", "2000.00")

    movimento = fechamentos(api)[0]["movimento"]

    assert movimento == {"entradas": "1200.50", "saidas": "89.90", "saldo": "1110.60"}


def test_diferenca_negativa_quando_o_banco_tem_menos_do_que_o_sistema_esperava(api, cenario):
    fechar(api, "2026-12-10", "11065.60", "2000.00")

    segundo = fechamentos(api)[0]

    assert resumo_de(segundo) == ("2026-12-10", "13065.60", "13110.60", "-45.00", "diferenca")


def test_diferenca_positiva_quando_o_banco_tem_mais(api, cenario):
    fechar(api, "2026-12-10", "11210.60", "2000.00")

    assert fechamentos(api)[0]["diferenca"] == "100.00"
    assert fechamentos(api)[0]["situacao"] == "diferenca"


def test_o_que_foi_lancado_no_dia_do_fechamento_anterior_ja_esta_no_saldo_dele(api):
    fechar(api, "2026-12-01", "1000.00", "0")
    lancar_despesa(api, valor="40.00", data="2026-12-01")
    lancar_despesa(api, valor="7.00", data="2026-12-02")

    fechar(api, "2026-12-02", "960.00", "0")

    segundo = fechamentos(api)[0]
    assert segundo["movimento"] == {"entradas": "0.00", "saidas": "7.00", "saldo": "-7.00"}
    assert segundo["esperado"] == "993.00"


def test_o_que_e_lancado_depois_do_dia_do_fechamento_fica_para_o_proximo(api):
    fechar(api, "2026-12-01", "1000.00", "0")
    lancar_receita(api, valor="25.00", data="2026-12-03")

    fechar(api, "2026-12-02", "1000.00", "0")

    assert fechamentos(api)[0]["diferenca"] == "0.00"


def test_lancamento_cancelado_nao_entra_no_movimento(api):
    fechar(api, "2026-12-01", "1000.00", "0")
    despesa = lancar_despesa(api, valor="300.00", data="2026-12-05")
    lancar_despesa(api, valor="10.00", data="2026-12-06")
    assert (
        api.patch(f"/api/despesas/{despesa['id']}/cancelar", json={"motivo": MOTIVO}).status_code
        == 200
    )

    fechar(api, "2026-12-10", "990.00", "0")

    assert fechamentos(api)[0]["movimento"]["saidas"] == "10.00"
    assert fechamentos(api)[0]["situacao"] == "confere"


def test_lancamento_corrigido_conta_uma_vez_so(api):
    fechar(api, "2026-12-01", "1000.00", "0")
    despesa = lancar_despesa(api, valor="300.00", data="2026-12-05")
    resposta = api.post(
        f"/api/despesas/{despesa['id']}/corrigir",
        json={
            "data_despesa": "2026-12-05",
            "valor": "30.00",
            "categoria_id": despesa["categoria"]["id"],
            "descricao": "Placa controladora",
            "favorecido": "Loja Robótica Ltda",
            "motivo": MOTIVO,
        },
    )
    assert resposta.status_code == 201, resposta.text

    fechar(api, "2026-12-10", "970.00", "0")

    assert fechamentos(api)[0]["movimento"]["saidas"] == "30.00"


def test_cancelar_o_lancamento_depois_do_fechamento_muda_a_diferenca(api):
    fechar(api, "2026-12-01", "1000.00", "0")
    despesa = lancar_despesa(api, valor="100.00", data="2026-12-05")
    fechar(api, "2026-12-10", "900.00", "0")
    assert fechamentos(api)[0]["situacao"] == "confere"

    api.patch(f"/api/despesas/{despesa['id']}/cancelar", json={"motivo": MOTIVO})

    assert fechamentos(api)[0]["diferenca"] == "-100.00"


def test_o_pagamento_da_empresa_padrinha_entra_no_movimento(api, novo_aluno):
    fechar(api, "2026-11-30", "1000.00", "0")
    cobranca_paga(api, novo_aluno, data="2026-12-03", valor="300.00")

    fechar(api, "2026-12-10", "1300.00", "0")

    segundo = fechamentos(api)[0]
    assert segundo["movimento"]["entradas"] == "300.00"
    assert segundo["situacao"] == "confere"


def test_so_conta_o_que_e_dinheiro_de_verdade_da_pendencia_e_cobranca_aberta_nao(api, novo_aluno):
    """Uma cobrança só emitida ainda não entrou: não está no movimento."""
    fechar(api, "2026-11-30", "1000.00", "0")
    padrinho = cobrancas.novo_padrinho(api)
    cobrancas.apadrinhar(api, novo_aluno("Bruno Dias"), padrinho)
    cobrancas.gerar(api, "2026-12")
    [cobranca] = cobrancas.cobrancas(api, padrinho_id=padrinho["id"])
    cobrancas.emitir(api, cobranca["id"], emissao="2026-12-01", vencimento="2026-12-20")

    fechar(api, "2026-12-10", "1000.00", "0")

    assert fechamentos(api)[0]["movimento"]["entradas"] == "0.00"


# ---------- Duas contas, uma soma ----------


def test_transferencia_entre_as_contas_nao_muda_o_total(api):
    fechar(api, "2026-12-01", "10000.00", "2000.00")

    # R$ 1.500 saíram da conta de mensalidades e entraram na principal
    fechar(api, "2026-12-10", "11500.00", "500.00")

    segundo = fechamentos(api)[0]
    assert segundo["saldo_total"] == "12000.00"
    assert segundo["diferenca"] == "0.00"


def test_o_saldo_negativo_de_uma_conta_entra_na_soma(api):
    fechar(api, "2026-12-01", "-300.00", "1000.00")

    assert fechamentos(api)[0]["saldo_total"] == "700.00"


def test_cada_conta_aparece_com_o_proprio_saldo_na_ordem_das_contas(api):
    informar(api, "mensalidades", "2026-12-01", "20.00")
    informar(api, "principal", "2026-12-01", "10.00")

    contas_do_fechamento = fechamentos(api)[0]["contas"]

    assert [c["conta"] for c in contas_do_fechamento] == [
        "Conta principal",
        "Conta de mensalidades",
    ]
    assert {"saldo_id", "conta_id", "conta", "valor"} == set(contas_do_fechamento[0])


def test_as_duas_contas_podem_ser_informadas_por_pessoas_diferentes_em_qualquer_ordem(
    api, api_como
):
    ana, bia = api_como(Perfil.OPERADOR), api_como(Perfil.OPERADOR)

    informar(bia, "mensalidades", "2026-12-01", "20.00")
    assert fechamentos(api) == []
    informar(ana, "principal", "2026-12-01", "10.00")

    assert fechamentos(api)[0]["saldo_total"] == "30.00"


# ---------- Vários fechamentos ----------


def test_tres_fechamentos_encadeados_do_mais_recente_para_o_mais_antigo(api):
    fechar(api, "2026-10-31", "1000.00", "0")
    lancar_receita(api, valor="100.00", data="2026-11-15")
    fechar(api, "2026-11-30", "1100.00", "0")
    lancar_despesa(api, valor="50.00", data="2026-12-10")
    fechar(api, "2026-12-14", "1050.00", "0")

    terceiro, segundo, primeiro = fechamentos(api)

    assert [f["data"] for f in (terceiro, segundo, primeiro)] == [
        "2026-12-14",
        "2026-11-30",
        "2026-10-31",
    ]
    assert (primeiro["situacao"], segundo["situacao"], terceiro["situacao"]) == (
        "primeiro",
        "confere",
        "confere",
    )
    assert terceiro["anterior_data"] == "2026-11-30"
    assert segundo["anterior_data"] == "2026-10-31"


def test_o_movimento_de_cada_periodo_nao_se_mistura(api):
    fechar(api, "2026-10-31", "0", "0")
    lancar_receita(api, valor="100.00", data="2026-11-15")
    fechar(api, "2026-11-30", "100.00", "0")
    lancar_receita(api, valor="7.00", data="2026-12-10")
    fechar(api, "2026-12-14", "107.00", "0")

    terceiro, segundo, _ = fechamentos(api)

    assert segundo["movimento"]["entradas"] == "100.00"
    assert terceiro["movimento"]["entradas"] == "7.00"


def test_informar_uma_data_no_meio_refaz_a_comparacao_das_duas_vizinhas(api):
    fechar(api, "2026-10-31", "1000.00", "0")
    lancar_receita(api, valor="100.00", data="2026-11-15")
    lancar_despesa(api, valor="30.00", data="2026-12-05")
    fechar(api, "2026-12-14", "1070.00", "0")
    assert fechamentos(api)[0]["anterior_data"] == "2026-10-31"
    assert fechamentos(api)[0]["situacao"] == "confere"

    fechar(api, "2026-11-30", "1100.00", "0")

    ultimo, meio, _ = fechamentos(api)
    assert (meio["data"], meio["situacao"]) == ("2026-11-30", "confere")
    assert (ultimo["anterior_data"], ultimo["situacao"]) == ("2026-11-30", "confere")
    assert ultimo["movimento"]["saidas"] == "30.00"


def test_cancelar_o_saldo_de_uma_conta_desfaz_o_fechamento(api):
    fechar(api, "2026-12-01", "10.00", "20.00")
    errado = informar(api, "principal", "2026-12-10", "1.00")
    informar(api, "mensalidades", "2026-12-10", "2.00")
    assert len(fechamentos(api)) == 2

    api.patch(f"/api/saldos-bancarios/{errado['id']}/cancelar", json={"motivo": MOTIVO})

    dados = conferencia(api)
    assert [f["data"] for f in dados["fechamentos"]] == ["2026-12-01"]
    [esperando] = dados["aguardando"]
    assert esperando["data"] == "2026-12-10"
    assert [c["nome"] for c in esperando["faltam"]] == ["Conta principal"]


def test_depois_de_cancelar_e_informar_de_novo_o_fechamento_volta(api):
    fechar(api, "2026-12-01", "10.00", "20.00")
    errado = informar(api, "principal", "2026-12-10", "1.00")
    informar(api, "mensalidades", "2026-12-10", "2.00")
    api.patch(f"/api/saldos-bancarios/{errado['id']}/cancelar", json={"motivo": MOTIVO})

    informar(api, "principal", "2026-12-10", "28.00")

    assert fechamentos(api)[0]["saldo_total"] == "30.00"
    assert conferencia(api)["aguardando"] == []


# ---------- Datas que ainda esperam alguma conta ----------


def test_so_aparecem_como_aguardando_as_datas_a_partir_do_primeiro_fechamento(api):
    informar(api, "principal", "2026-11-20", "1.00")  # antes do 1º fechamento: não compara com nada
    fechar(api, "2026-11-30", "10.00", "20.00")
    informar(api, "mensalidades", "2026-12-12", "5.00")

    aguardando = conferencia(api)["aguardando"]

    assert [a["data"] for a in aguardando] == ["2026-12-12"]


def test_data_incompleta_entre_dois_fechamentos_aparece_e_ao_completar_refaz_a_comparacao(api):
    fechar(api, "2026-12-01", "10.00", "20.00")
    fechar(api, "2026-12-10", "10.00", "20.00")
    informar(api, "principal", "2026-12-05", "300.00")

    [pendente] = conferencia(api)["aguardando"]
    assert pendente["data"] == "2026-12-05"
    assert [c["nome"] for c in pendente["faltam"]] == ["Conta de mensalidades"]
    assert [f["data"] for f in fechamentos(api)] == ["2026-12-10", "2026-12-01"]

    informar(api, "mensalidades", "2026-12-05", "20.00")

    assert conferencia(api)["aguardando"] == []
    assert [f["data"] for f in fechamentos(api)] == ["2026-12-10", "2026-12-05", "2026-12-01"]


def test_sem_nenhum_fechamento_todas_as_datas_incompletas_aparecem_em_ordem(api):
    informar(api, "principal", "2026-12-01", "1.00")
    informar(api, "mensalidades", "2026-12-03", "2.00")
    informar(api, "principal", "2026-12-02", "3.00")

    assert [a["data"] for a in conferencia(api)["aguardando"]] == [
        "2026-12-03",
        "2026-12-02",
        "2026-12-01",
    ]


def test_aguardando_traz_so_as_12_datas_mais_recentes(api):
    for dia in range(1, 15):
        informar(api, "principal", f"2026-12-{dia:02d}", "1.00")

    aguardando = conferencia(api)["aguardando"]

    assert len(aguardando) == 12
    assert aguardando[0]["data"] == "2026-12-14"


# ---------- Contas inativas e contas novas ----------


def test_conta_desativada_deixa_de_ser_exigida_no_fechamento(api):
    informar(api, "principal", "2026-12-01", "10.00")
    assert fechamentos(api) == []

    api.put(
        f"/api/contas-bancarias/{contas(api)['mensalidades']}",
        json={"nome": "Conta de mensalidades", "ativo": False},
    )

    [fechamento] = fechamentos(api)
    assert fechamento["saldo_total"] == "10.00"
    assert [c["nome"] for c in conferencia(api)["contas"]] == ["Conta principal"]


def test_o_saldo_de_conta_desativada_continua_na_soma_da_data_em_que_foi_informado(api):
    fechar(api, "2026-12-01", "10.00", "20.00")
    api.put(
        f"/api/contas-bancarias/{contas(api)['mensalidades']}",
        json={"nome": "Conta de mensalidades", "ativo": False},
    )

    [fechamento] = fechamentos(api)

    assert fechamento["saldo_total"] == "30.00"
    assert len(fechamento["contas"]) == 2


def nova_conta(cliente, nome="Conta de eventos") -> dict:
    resposta = cliente.post("/api/contas-bancarias", json={"nome": nome})
    assert resposta.status_code == 201, resposta.text
    return resposta.json()


def test_uma_conta_nova_vale_zero_nos_dias_anteriores_e_nao_fura_a_conferencia(api):
    fechar(api, "2026-12-01", "10.00", "20.00")
    fechar(api, "2026-12-10", "10.00", "25.00")

    nova_conta(api)  # cadastrada em 15/12

    dados = conferencia(api)
    assert [f["data"] for f in dados["fechamentos"]] == ["2026-12-10", "2026-12-01"]
    assert [f["saldo_total"] for f in dados["fechamentos"]] == ["35.00", "30.00"]
    assert dados["fechamentos"][0]["diferenca"] == "5.00"
    assert dados["aguardando"] == []
    assert [c["nome"] for c in dados["contas"]][-1] == "Conta de eventos"


def test_a_conta_nova_e_exigida_no_dia_do_cadastro_e_nos_seguintes(api):
    fechar(api, "2026-12-10", "10.00", "20.00")
    nova = nova_conta(api)  # cadastrada em 15/12
    informar(api, "principal", "2026-12-15", "10.00")
    informar(api, "mensalidades", "2026-12-15", "20.00")

    dados = conferencia(api)
    assert [f["data"] for f in dados["fechamentos"]] == ["2026-12-10"]
    assert dados["aguardando"][0]["data"] == "2026-12-15"
    assert [c["id"] for c in dados["aguardando"][0]["faltam"]] == [nova["id"]]

    api.post(
        "/api/saldos-bancarios",
        json={"conta_id": nova["id"], "data_saldo": "2026-12-15", "valor": "5.00"},
    )
    assert [f["data"] for f in fechamentos(api)] == ["2026-12-15", "2026-12-10"]


def test_o_dia_anterior_ao_cadastro_nao_espera_pela_conta_nova(api):
    nova_conta(api)  # cadastrada em 15/12
    informar(api, "principal", "2026-12-14", "10.00")
    informar(api, "mensalidades", "2026-12-14", "20.00")

    [fechamento] = fechamentos(api)
    assert fechamento["data"] == "2026-12-14"
    assert conferencia(api)["aguardando"] == []


def test_saldo_informado_para_a_conta_nova_num_dia_anterior_entra_na_soma(api):
    fechar(api, "2026-12-01", "10.00", "20.00")
    nova = nova_conta(api)

    resposta = api.post(
        "/api/saldos-bancarios",
        json={"conta_id": nova["id"], "data_saldo": "2026-12-01", "valor": "5.00"},
    )

    assert resposta.status_code == 201
    assert fechamentos(api)[0]["saldo_total"] == "35.00"
    assert len(fechamentos(api)[0]["contas"]) == 3


def test_conta_cadastrada_ja_inativa_nunca_e_exigida(api):
    fechar(api, "2026-12-01", "10.00", "20.00")
    api.post("/api/contas-bancarias", json={"nome": "Conta velha", "ativo": False})

    assert len(fechamentos(api)) == 1
    assert conferencia(api)["aguardando"] == []


def test_sem_nenhuma_conta_ativa_nao_ha_fechamento(api):
    fechar(api, "2026-12-01", "10.00", "20.00")
    for id_ in contas(api).values():
        api.put(f"/api/contas-bancarias/{id_}", json={"nome": f"Conta {id_}", "ativo": False})

    dados = conferencia(api)

    assert dados["contas"] == []
    assert dados["fechamentos"] == []
    assert dados["aguardando"] == []


# ---------- A regra pura ----------


class Conta:
    def __init__(self, id, nome, ativo=True, vigente_desde=date(2000, 1, 1)):
        self.id, self.nome, self.ativo, self.vigente_desde = id, nome, ativo, vigente_desde


def saldo(saldo_id, conta_id, dia, valor):
    return nucleo.SaldoDaConta(saldo_id, conta_id, f"Conta {conta_id}", Decimal(valor), dia)


def movimento(entradas="0", saidas="0"):
    zero = Parcela(Decimal("0.00"), 0)
    return Movimento(Parcela(Decimal(entradas), 1), zero, zero, Parcela(Decimal(saidas), 1))


def test_a_regra_pura_nao_mostra_mais_que_36_fechamentos():
    primeiro = date(2020, 1, 1)
    saldos = [saldo(i, 1, primeiro + timedelta(days=i), "10") for i in range(40)]

    lista, _ = nucleo.montar([Conta(1, "Única")], saldos, {})

    assert len(lista) == nucleo.LIMITE_DE_FECHAMENTOS == 36
    assert lista[0].data == primeiro + timedelta(days=39)


def test_a_regra_pura_soma_os_movimentos_so_do_periodo():
    dias = {
        date(2026, 1, 1): movimento(saidas="5"),
        date(2026, 1, 2): movimento(entradas="10"),
        date(2026, 1, 3): movimento(entradas="20", saidas="1"),
        date(2026, 1, 4): movimento(entradas="40"),
    }
    saldos = [saldo(1, 1, date(2026, 1, 1), "100"), saldo(2, 1, date(2026, 1, 3), "129")]

    lista, _ = nucleo.montar([Conta(1, "Única")], saldos, dias)

    assert lista[0].esperado == Decimal("129.00")
    assert lista[0].diferenca == Decimal("0.00")


def test_a_regra_pura_sem_contas_ativas_nao_fecha_nada():
    lista, esperando = nucleo.montar([], [saldo(1, 1, date(2026, 1, 1), "1")], {})

    assert lista == []
    assert esperando == []


# ---------- Esquema, perfis e desempenho ----------


def test_a_resposta_tem_so_totais_e_nomes_sem_dados_pessoais(api, cenario):
    fechar(api, "2026-12-10", "11110.60", "2000.00")
    dados = conferencia(api)

    assert set(dados) == {"contas", "fechamentos", "aguardando"}
    assert set(dados["fechamentos"][0]) == {
        "data",
        "saldo_total",
        "contas",
        "anterior_data",
        "anterior_total",
        "movimento",
        "esperado",
        "diferenca",
        "situacao",
    }
    texto = str(dados)
    for proibido in ("@", "Ana Lima", "Loja Robótica", "Mineração", "senha"):
        assert proibido not in texto


def test_sem_login_nao_acessa(sem_login):
    assert sem_login.get("/api/conferencia-bancaria").status_code == 401
    assert (
        sem_login.get(
            "/api/conferencia-bancaria", headers={"Authorization": "Bearer x"}
        ).status_code
        == 401
    )


@pytest.mark.parametrize("perfil", PERFIS_DO_FINANCEIRO)
def test_todos_os_perfis_veem_a_conferencia(api, api_como, perfil):
    fechar(api, "2026-12-01", "10.00", "20.00")

    assert fechamentos(api_como(perfil))[0]["saldo_total"] == "30.00"


@pytest.mark.parametrize("metodo", ["POST", "PUT", "PATCH", "DELETE"])
def test_a_conferencia_so_pode_ser_lida(api, metodo):
    assert api.request(metodo, "/api/conferencia-bancaria", json={}).status_code == 405


def test_ignora_parametros(api, cenario):
    fechar(api, "2026-12-10", "11110.60", "2000.00")

    assert api.get("/api/conferencia-bancaria", params={"mes": "2020-01"}).json() == conferencia(
        api
    )


def test_consultar_nao_altera_nada(api, cenario):
    fechar(api, "2026-12-10", "11110.60", "2000.00")
    antes = (api.get("/api/saldos-bancarios").json(), api.get("/api/caixa").json())

    for _ in range(3):
        conferencia(api)

    assert (api.get("/api/saldos-bancarios").json(), api.get("/api/caixa").json()) == antes


def contar_consultas(api) -> int:
    total = 0

    def conta(*_):
        nonlocal total
        total += 1

    event.listen(engine, "before_cursor_execute", conta)
    try:
        assert api.get("/api/conferencia-bancaria").status_code == 200
    finally:
        event.remove(engine, "before_cursor_execute", conta)
    return total


def test_o_numero_de_consultas_nao_depende_de_quantos_fechamentos_nem_lancamentos(api):
    fechar(api, "2026-11-01", "100.00", "0")
    fechar(api, "2026-11-02", "100.00", "0")
    com_pouco = contar_consultas(api)

    for dia in range(3, 14):
        lancar_despesa(api, valor="1.00", data=f"2026-11-{dia:02d}", descricao=f"Despesa {dia}")
        lancar_receita(api, valor="2.00", data=f"2026-11-{dia:02d}", origem=f"Origem {dia}")
        fechar(api, f"2026-11-{dia:02d}", "100.00", "0")
    com_muito = contar_consultas(api)

    assert com_muito == com_pouco


def test_a_regra_pura_so_exige_a_conta_a_partir_da_vigencia():
    contas_ = [Conta(1, "Antiga"), Conta(2, "Nova", vigente_desde=date(2026, 1, 10))]
    saldos = [
        saldo(1, 1, date(2026, 1, 9), "100"),
        saldo(2, 1, date(2026, 1, 10), "100"),
        saldo(3, 1, date(2026, 1, 11), "100"),
        saldo(4, 2, date(2026, 1, 11), "50"),
    ]

    lista, esperando = nucleo.montar(contas_, saldos, {})

    assert [f.data for f in lista] == [date(2026, 1, 11), date(2026, 1, 9)]
    assert [f.saldo_total for f in lista] == [Decimal("150.00"), Decimal("100.00")]
    # O dia 10 (o da vigência) já exige a conta nova e fica entre os dois fechamentos
    assert [(a.data, [c.nome for c in a.faltam]) for a in esperando] == [
        (date(2026, 1, 10), ["Nova"])
    ]


def test_a_regra_pura_mostra_a_conta_nova_faltando_a_partir_do_dia_da_vigencia():
    contas_ = [Conta(1, "Antiga"), Conta(2, "Nova", vigente_desde=date(2026, 1, 10))]
    saldos = [saldo(1, 1, date(2026, 1, 9), "100"), saldo(2, 1, date(2026, 1, 10), "100")]

    lista, esperando = nucleo.montar(contas_, saldos, {})

    assert [f.data for f in lista] == [date(2026, 1, 9)]
    assert [(a.data, [c.nome for c in a.faltam]) for a in esperando] == [
        (date(2026, 1, 10), ["Nova"])
    ]
