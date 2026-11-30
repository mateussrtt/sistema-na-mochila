"""Relatório por empresa padrinha (RF32): o que foi cobrado e pago em cada mês e os alunos.

Os testes rodam "em 5 de novembro de 2026". Os cenários reaproveitam os ajudantes dos testes das
cobranças das empresas.
"""

from decimal import Decimal

import pytest
from sqlalchemy import event

from app.core.acesso import PERFIS_DO_FINANCEIRO
from app.db.session import engine
from tests import test_cobrancas as cobrancas
from tests.test_cobrancas import hoje_fixo  # noqa: F401 (fixture: todos os testes rodam em 5/11)

MOTIVO = "Lançado por engano"


def relatorio(cliente, padrinho_id: int) -> dict:
    resposta = cliente.get(f"/api/padrinhos/{padrinho_id}/relatorio")
    assert resposta.status_code == 200, resposta.text
    return resposta.json()


def zerado(**campos) -> dict:
    return {"cobrado": "0.00", "pago": "0.00", "em_aberto": "0.00", "cancelado": "0.00"} | campos


def cobranca_do_mes(api, novo_aluno, padrinho, mes="2026-11", alunos=2, prefixo="Aluno"):
    """Apadrinha `alunos` alunos de R$ 150,00 (se ainda não) e devolve a cobrança do mês."""
    for i in range(alunos):
        cobrancas.apadrinhar(api, novo_aluno(f"{prefixo} {padrinho['id']} {i}"), padrinho)
    cobrancas.gerar(api, mes)
    return cobrancas.cobrancas(api, padrinho_id=padrinho["id"], mes=mes)[0]


def pagar(api, cobranca, numero, valor="300.00", data="2026-11-04", **nota):
    resposta = cobrancas.emitir(api, cobranca["id"], numero=numero, **nota)
    assert resposta.status_code == 200, resposta.text
    resposta = cobrancas.pagar(
        api,
        cobranca["id"],
        valor_pago=valor,
        data_pagamento=data,
        observacao="Valor combinado com a empresa",
    )
    assert resposta.status_code == 201, resposta.text


@pytest.fixture
def padrinho(api) -> dict:
    return cobrancas.novo_padrinho(api, emitir_ate_dia=10)


# ---------- O relatório ----------


def test_empresa_sem_cobranca_nem_aluno_tem_o_relatorio_vazio(api, padrinho):
    dados = relatorio(api, padrinho["id"])

    assert dados == {
        "empresa": {"id": padrinho["id"], "nome": "Sartori Serviços", "ativo": True},
        "total": zerado(),
        "meses": [],
        "alunos_apadrinhados": [],
    }


def test_cobranca_ainda_sem_nota_aparece_como_cobrada_e_em_aberto(api, novo_aluno, padrinho):
    cobranca = cobranca_do_mes(api, novo_aluno, padrinho)

    dados = relatorio(api, padrinho["id"])

    assert dados["total"] == zerado(cobrado="300.00", em_aberto="300.00")
    [mes] = dados["meses"]
    assert mes["mes"] == "2026-11-01"
    assert mes["cobrado"] == "300.00"
    [linha] = mes["cobrancas"]
    assert linha == {
        "id": cobranca["id"],
        "situacao": "a_emitir",
        "emissao_atrasada": False,
        "valor": "300.00",
        "alunos": 2,
        "numero_nota": None,
        "data_vencimento": "2026-11-25",
        "dias_em_atraso": 0,
        "valor_pago": None,
        "data_pagamento": None,
    }


def test_nota_fora_do_prazo_da_empresa_aparece_como_emissao_atrasada(api, novo_aluno):
    padrinho = cobrancas.novo_padrinho(api, emitir_ate_dia=4)
    cobranca_do_mes(api, novo_aluno, padrinho)

    [linha] = relatorio(api, padrinho["id"])["meses"][0]["cobrancas"]

    assert (linha["situacao"], linha["emissao_atrasada"]) == ("a_emitir", True)


def test_cobranca_paga_mostra_o_valor_e_a_data_do_pagamento(api, novo_aluno, padrinho):
    cobranca = cobranca_do_mes(api, novo_aluno, padrinho)
    pagar(api, cobranca, "NF-1")

    dados = relatorio(api, padrinho["id"])

    assert dados["total"] == zerado(cobrado="300.00", pago="300.00")
    [linha] = dados["meses"][0]["cobrancas"]
    assert (linha["situacao"], linha["numero_nota"]) == ("paga", "NF-1")
    assert (linha["valor_pago"], linha["data_pagamento"]) == ("300.00", "2026-11-04")


def test_pagou_um_valor_diferente_conta_o_que_entrou(api, novo_aluno, padrinho):
    cobranca = cobranca_do_mes(api, novo_aluno, padrinho)
    pagar(api, cobranca, "NF-1", valor="280.00")

    total = relatorio(api, padrinho["id"])["total"]

    assert total == zerado(cobrado="300.00", pago="280.00")


def test_nota_emitida_vencida_aparece_atrasada_com_os_dias(api, novo_aluno, padrinho):
    cobranca = cobranca_do_mes(api, novo_aluno, padrinho)
    cobrancas.emitir(api, cobranca["id"], emissao="2026-11-01", vencimento="2026-11-01")

    [linha] = relatorio(api, padrinho["id"])["meses"][0]["cobrancas"]

    assert (linha["situacao"], linha["dias_em_atraso"]) == ("atrasada", 4)


def test_cobranca_cancelada_nao_conta_como_cobrada(api, novo_aluno, padrinho):
    cobranca = cobranca_do_mes(api, novo_aluno, padrinho)
    resposta = api.patch(f"/api/cobrancas/{cobranca['id']}/cancelar", json={"motivo": MOTIVO})
    assert resposta.status_code == 200, resposta.text

    dados = relatorio(api, padrinho["id"])

    assert dados["total"] == zerado(cancelado="300.00")
    assert dados["meses"][0]["cobrancas"][0]["situacao"] == "cancelada"


def test_pagamento_cancelado_deixa_de_contar_como_pago(api, novo_aluno, padrinho):
    cobranca = cobranca_do_mes(api, novo_aluno, padrinho)
    pagar(api, cobranca, "NF-1")
    resposta = api.patch(
        f"/api/cobrancas/{cobranca['id']}/pagamento/cancelar", json={"motivo": MOTIVO}
    )
    assert resposta.status_code == 200, resposta.text

    dados = relatorio(api, padrinho["id"])

    assert dados["total"]["pago"] == "0.00"
    # Volta a ser uma nota emitida, ainda por pagar
    assert dados["total"]["em_aberto"] == "300.00"
    [linha] = dados["meses"][0]["cobrancas"]
    assert (linha["valor_pago"], linha["data_pagamento"]) == (None, None)


def test_cada_mes_aparece_do_mais_recente_para_o_mais_antigo(api, novo_aluno, padrinho):
    cobrancas.apadrinhar(api, novo_aluno("Bruno Dias"), padrinho)
    for mes in ("2026-09", "2026-11", "2026-10"):
        cobrancas.gerar(api, mes)

    dados = relatorio(api, padrinho["id"])

    assert [m["mes"] for m in dados["meses"]] == ["2026-11-01", "2026-10-01", "2026-09-01"]
    assert dados["total"]["cobrado"] == "450.00"


def test_o_total_e_a_soma_dos_meses(api, novo_aluno, padrinho):
    cobrancas.apadrinhar(api, novo_aluno("Bruno Dias"), padrinho)
    for mes, numero in (("2026-09", "NF-9"), ("2026-10", "NF-10"), ("2026-11", "NF-11")):
        cobrancas.gerar(api, mes)
        [cobranca] = cobrancas.cobrancas(api, padrinho_id=padrinho["id"], mes=mes)
        if mes != "2026-11":
            pagar(
                api, cobranca, numero, valor="150.00", emissao=f"{mes}-03", vencimento=f"{mes}-25"
            )

    dados = relatorio(api, padrinho["id"])

    for campo in ("cobrado", "pago", "em_aberto", "cancelado"):
        soma = sum((Decimal(m[campo]) for m in dados["meses"]), Decimal("0.00"))
        assert Decimal(dados["total"][campo]) == soma
    assert dados["total"] == zerado(cobrado="450.00", pago="300.00", em_aberto="150.00")


def test_cobranca_complementar_fica_no_mesmo_mes(api, novo_aluno, padrinho):
    primeira = cobranca_do_mes(api, novo_aluno, padrinho)
    cobrancas.emitir(api, primeira["id"])
    cobrancas.apadrinhar(api, novo_aluno("Aluno Novo"), padrinho)
    cobrancas.gerar(api)

    dados = relatorio(api, padrinho["id"])

    [mes] = dados["meses"]
    assert (mes["cobrado"], len(mes["cobrancas"])) == ("450.00", 2)
    assert sorted(c["alunos"] for c in mes["cobrancas"]) == [1, 2]


def test_so_aparecem_as_cobrancas_da_empresa_pedida(api, novo_aluno, padrinho):
    cobranca_do_mes(api, novo_aluno, padrinho, alunos=2)
    outra = cobrancas.novo_padrinho(api, "Outra Empresa")
    cobranca_do_mes(api, novo_aluno, outra, alunos=1, prefixo="Outro")

    assert relatorio(api, padrinho["id"])["total"]["cobrado"] == "300.00"
    assert relatorio(api, outra["id"])["total"]["cobrado"] == "150.00"


# ---------- Os alunos apadrinhados ----------


def test_lista_os_alunos_com_matricula_ativa_em_ordem_alfabetica(api, novo_aluno, padrinho):
    for nome in ("Carla Reis", "Ana Lima", "Bruno Dias"):
        cobrancas.apadrinhar(api, novo_aluno(nome), padrinho, valor_mensalidade="120.00")

    alunos = relatorio(api, padrinho["id"])["alunos_apadrinhados"]

    assert [a["nome"] for a in alunos] == ["Ana Lima", "Bruno Dias", "Carla Reis"]
    assert alunos[0]["valor_mensalidade"] == "120.00"
    assert set(alunos[0]) == {
        "aluno_id",
        "nome",
        "matricula_id",
        "data_inicio",
        "valor_mensalidade",
    }


def test_matricula_encerrada_ou_de_outra_empresa_ou_sem_empresa_nao_aparece(
    api, novo_aluno, matricula, padrinho
):
    cobrancas.apadrinhar(api, novo_aluno("Ana Lima"), padrinho)
    saiu = cobrancas.apadrinhar(api, novo_aluno("Bruno Dias"), padrinho)
    api.patch(f"/api/matriculas/{saiu['id']}/encerrar", json={"data_encerramento": "2026-10-31"})
    cobrancas.apadrinhar(api, novo_aluno("Carla Reis"), cobrancas.novo_padrinho(api, "Outra"))
    matricula("Daniel Souza")

    alunos = relatorio(api, padrinho["id"])["alunos_apadrinhados"]

    assert [a["nome"] for a in alunos] == ["Ana Lima"]


def test_aluno_que_saiu_continua_nas_cobrancas_ja_geradas_mas_nao_na_lista(
    api, novo_aluno, padrinho
):
    saiu = cobrancas.apadrinhar(api, novo_aluno("Bruno Dias"), padrinho)
    cobrancas.gerar(api)
    api.patch(f"/api/matriculas/{saiu['id']}/encerrar", json={"data_encerramento": "2026-11-02"})

    dados = relatorio(api, padrinho["id"])

    assert dados["alunos_apadrinhados"] == []
    assert dados["meses"][0]["cobrancas"][0]["alunos"] == 1


def test_empresa_inativa_continua_com_o_historico(api, novo_aluno, padrinho):
    cobranca_do_mes(api, novo_aluno, padrinho)
    corpo = {k: padrinho[k] for k in ("nome", "telefone", "email", "dia_vencimento")} | {
        "ativo": False,
        "emitir_ate_dia": 10,
    }
    assert api.put(f"/api/padrinhos/{padrinho['id']}", json=corpo).status_code == 200

    dados = relatorio(api, padrinho["id"])

    assert dados["empresa"]["ativo"] is False
    assert dados["total"]["cobrado"] == "300.00"
    assert len(dados["alunos_apadrinhados"]) == 2


# ---------- Igual às telas de cobrança ----------


def test_bate_com_a_lista_de_cobrancas_da_empresa(api, novo_aluno, padrinho):
    cobrancas.apadrinhar(api, novo_aluno("Bruno Dias"), padrinho)
    for mes, numero in (("2026-10", "NF-10"), ("2026-11", "NF-11")):
        cobrancas.gerar(api, mes)
        [cobranca] = cobrancas.cobrancas(api, padrinho_id=padrinho["id"], mes=mes)
        pagar(api, cobranca, numero, valor="150.00", emissao=f"{mes}-03", vencimento=f"{mes}-25")

    lista = {c["id"]: c for c in cobrancas.cobrancas(api, padrinho_id=padrinho["id"])}
    dados = relatorio(api, padrinho["id"])

    linhas = [c for m in dados["meses"] for c in m["cobrancas"]]
    assert {c["id"] for c in linhas} == set(lista)
    for linha in linhas:
        da_lista = lista[linha["id"]]
        assert linha["valor"] == da_lista["valor"]
        assert linha["situacao"] == da_lista["situacao"]
        assert linha["valor_pago"] == da_lista["pagamento"]["valor_pago"]


# ---------- Perfis, métodos, erros e privacidade ----------


def test_sem_login_nao_acessa(sem_login):
    assert sem_login.get("/api/padrinhos/1/relatorio").status_code == 401


@pytest.mark.parametrize("perfil", PERFIS_DO_FINANCEIRO)
def test_todos_os_perfis_veem_o_relatorio(api, api_como, novo_aluno, padrinho, perfil):
    cobranca_do_mes(api, novo_aluno, padrinho)

    dados = relatorio(api_como(perfil), padrinho["id"])

    assert dados["total"]["cobrado"] == "300.00"
    assert len(dados["alunos_apadrinhados"]) == 2


def test_empresa_inexistente_da_404(api):
    resposta = api.get("/api/padrinhos/999/relatorio")

    assert resposta.status_code == 404
    assert resposta.json()["detail"] == "Padrinho não encontrado"


@pytest.mark.parametrize("id_ruim", ["0", "-1", "2147483648", "abc", "1.5"])
def test_id_fora_do_limite_da_422_e_nunca_500(api, id_ruim):
    assert api.get(f"/api/padrinhos/{id_ruim}/relatorio").status_code == 422


@pytest.mark.parametrize("metodo", ["POST", "PUT", "PATCH", "DELETE"])
def test_o_relatorio_so_pode_ser_lido(api, padrinho, metodo):
    resposta = api.request(metodo, f"/api/padrinhos/{padrinho['id']}/relatorio", json={})

    assert resposta.status_code == 405


def test_ignora_parametros_na_consulta(api, novo_aluno, padrinho):
    cobranca_do_mes(api, novo_aluno, padrinho)

    com = api.get(f"/api/padrinhos/{padrinho['id']}/relatorio", params={"mes": "2020-01"})

    assert com.json() == relatorio(api, padrinho["id"])


def test_a_resposta_nao_traz_contato_nem_cnpj_da_empresa_nem_dados_do_aluno(api, novo_aluno):
    padrinho = cobrancas.novo_padrinho(api, cnpj="11.222.333/0001-81", contato="Dona Rita")
    cobranca_do_mes(api, novo_aluno, padrinho)

    texto = str(relatorio(api, padrinho["id"]))

    for proibido in (
        "financeiro@",
        "98888",
        "11222333",
        "Rita",
        "escola",
        "nascimento",
        "Ana Prado",
    ):
        assert proibido not in texto
    assert set(relatorio(api, padrinho["id"])["empresa"]) == {"id", "nome", "ativo"}


def test_consultar_nao_altera_nada(api, novo_aluno, padrinho):
    cobranca_do_mes(api, novo_aluno, padrinho)
    antes = cobrancas.cobrancas(api)

    for _ in range(3):
        relatorio(api, padrinho["id"])

    assert cobrancas.cobrancas(api) == antes


# ---------- Desempenho: não faz uma consulta por mês nem por aluno ----------


def contar_consultas(api, padrinho_id: int) -> int:
    total = 0

    def conta(*_):
        nonlocal total
        total += 1

    event.listen(engine, "before_cursor_execute", conta)
    try:
        assert api.get(f"/api/padrinhos/{padrinho_id}/relatorio").status_code == 200
    finally:
        event.remove(engine, "before_cursor_execute", conta)
    return total


def test_o_numero_de_consultas_nao_depende_de_meses_nem_de_alunos(api, novo_aluno, padrinho):
    cobrancas.apadrinhar(api, novo_aluno("Aluno 00"), padrinho)
    cobrancas.gerar(api, "2026-11")
    com_pouco = contar_consultas(api, padrinho["id"])

    for i in range(1, 6):
        cobrancas.apadrinhar(api, novo_aluno(f"Aluno {i:02d}"), padrinho)
    for mes in ("2026-05", "2026-06", "2026-07", "2026-08", "2026-09", "2026-10", "2026-11"):
        cobrancas.gerar(api, mes)
    com_muito = contar_consultas(api, padrinho["id"])

    assert com_muito == com_pouco
