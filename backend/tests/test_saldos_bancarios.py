"""Saldo informado de cada conta bancária (RF33): quem informa, o que se valida e o cancelamento.

O saldo informado não é um lançamento: não mexe no caixa. Os testes rodam "em 15 de dezembro de
2026".
"""

from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import event, select, update
from sqlalchemy.exc import IntegrityError

from app.core import tempo
from app.core.acesso import PERFIS_DO_FINANCEIRO
from app.db.session import engine
from app.models import Perfil, SaldoBancario, Usuario
from app.routers import saldos_bancarios as rota_saldos

HOJE = date(2026, 12, 15)
MOTIVO = "Digitado na conta errada"


@pytest.fixture(autouse=True)
def hoje_fixo(monkeypatch):
    monkeypatch.setattr(tempo, "hoje", lambda: HOJE)


def contas(cliente) -> dict[str, int]:
    """{"principal": id, "mensalidades": id}: as duas contas que já vêm cadastradas."""
    lista = cliente.get("/api/contas-bancarias").json()
    return {"principal": lista[0]["id"], "mensalidades": lista[1]["id"]}


def corpo(cliente, **campos) -> dict:
    return {
        "conta_id": contas(cliente)["principal"],
        "data_saldo": "2026-12-10",
        "valor": "1500.00",
    } | campos


def informar(cliente, **campos):
    return cliente.post("/api/saldos-bancarios", json=corpo(cliente, **campos))


def criar(cliente, **campos) -> dict:
    resposta = informar(cliente, **campos)
    assert resposta.status_code == 201, resposta.text
    return resposta.json()


def cancelar(cliente, saldo_id, motivo=MOTIVO):
    return cliente.patch(f"/api/saldos-bancarios/{saldo_id}/cancelar", json={"motivo": motivo})


def listar(cliente, **filtros) -> list[dict]:
    resposta = cliente.get("/api/saldos-bancarios", params=filtros)
    assert resposta.status_code == 200, resposta.text
    return resposta.json()


def erros_de(resposta) -> dict[str, str]:
    assert resposta.status_code == 422, resposta.text
    return {
        str(e["loc"][-1]): e["msg"].removeprefix("Value error, ") for e in resposta.json()["detail"]
    }


def no_banco(db) -> list[SaldoBancario]:
    db.expire_all()
    return list(db.scalars(select(SaldoBancario).order_by(SaldoBancario.id)))


# ---------- Informar ----------


def test_informa_o_saldo_de_uma_conta(api, db):
    resposta = informar(api, observacao="Extrato de 10/12")

    assert resposta.status_code == 201
    dados = resposta.json()
    assert dados["conta"] == {
        "id": contas(api)["principal"],
        "nome": "Conta principal",
        "ativo": True,
        "vigente_desde": "2000-01-01",
    }
    assert (dados["data_saldo"], dados["valor"], dados["observacao"]) == (
        "2026-12-10",
        "1500.00",
        "Extrato de 10/12",
    )
    assert dados["registrado_por"].startswith("Administrador") or dados["registrado_por"]
    assert dados["cancelamento"] is None
    [gravado] = no_banco(db)
    assert gravado.valor == Decimal("1500.00")


def test_guarda_quem_informou_e_quando(api, api_como, db):
    operador = api_como(Perfil.OPERADOR)
    criar(operador)

    [gravado] = no_banco(db)
    assert gravado.criado_por.perfil == Perfil.OPERADOR
    assert gravado.criado_em is not None


def test_a_resposta_so_traz_o_nome_de_quem_informou(api):
    texto = str(criar(api))

    assert "@" not in texto
    assert "senha" not in texto.lower()


def test_o_saldo_pode_ser_negativo(api):
    assert criar(api, valor="-320.50")["valor"] == "-320.50"


def test_o_saldo_pode_ser_zero(api):
    assert criar(api, valor="0")["valor"] == "0.00"


@pytest.mark.parametrize(
    ("digitado", "guardado"),
    [("1234,5", "1234.50"), (1234.5, "1234.50"), ("  99,99 ", "99.99"), (10, "10.00")],
)
def test_aceita_virgula_e_numero(api, digitado, guardado):
    assert criar(api, valor=digitado)["valor"] == guardado


def test_a_data_de_hoje_vale_e_a_de_amanha_nao(api):
    assert informar(api, data_saldo="2026-12-15").status_code == 201
    resposta = informar(api, data_saldo="2026-12-16")
    assert erros_de(resposta)["data_saldo"] == "A data do saldo não pode ser no futuro"


def test_a_data_muito_antiga_nao_vale(api):
    assert (
        erros_de(informar(api, data_saldo="1999-12-31"))["data_saldo"]
        == "Essa data é antiga demais"
    )
    assert informar(api, data_saldo="2000-01-01").status_code == 201


@pytest.mark.parametrize(
    "valor", ["abc", "NaN", "Infinity", "-Infinity", "1e999", "1.234", [], {}, True]
)
def test_recusa_valor_invalido(api, db, valor):
    assert "valor" in erros_de(informar(api, valor=valor))
    assert no_banco(db) == []


def test_limites_do_valor(api):
    assert informar(api, valor="99999999.99").status_code == 201
    assert informar(api, data_saldo="2026-12-09", valor="-99999999.99").status_code == 201
    resposta = informar(api, data_saldo="2026-12-08", valor="100000000")
    assert erros_de(resposta)["valor"] == "O saldo é alto demais"
    assert informar(api, data_saldo="2026-12-07", valor="-100000000").status_code == 422


def test_mensagens_em_portugues(api):
    assert erros_de(informar(api, valor=""))["valor"] == "Informe o saldo da conta"
    assert erros_de(informar(api, valor="1.234"))["valor"] == "Use no máximo 2 casas decimais"
    assert erros_de(informar(api, valor="abc"))["valor"] == "Informe um valor válido"
    assert erros_de(informar(api, data_saldo=""))["data_saldo"] == "Informe a data do saldo"


def test_campos_ausentes_caem_em_mensagens_em_portugues(api, db):
    erros = erros_de(api.post("/api/saldos-bancarios", json={}))

    assert erros == {
        "conta_id": "Escolha a conta",
        "data_saldo": "Informe a data do saldo",
        "valor": "Informe o saldo da conta",
    }
    assert no_banco(db) == []


@pytest.mark.parametrize(
    "conta_id", [None, "", " ", True, False, 0, -1, 2147483648, "abc", 1.5, [], {}]
)
def test_recusa_conta_invalida(api, db, conta_id):
    assert "conta_id" in erros_de(informar(api, conta_id=conta_id))
    assert no_banco(db) == []


@pytest.mark.parametrize("data", ["2026-02-30", "15/12/2026", "ontem", 20261210, [], {}, True])
def test_recusa_data_invalida(api, data):
    assert "data_saldo" in erros_de(informar(api, data_saldo=data))


def test_conta_que_nao_existe_da_422(api):
    resposta = informar(api, conta_id=999999)

    assert erros_de(resposta) == {"conta_id": "Conta não encontrada"}


def test_conta_inativa_nao_recebe_saldo(api):
    conta = api.post("/api/contas-bancarias", json={"nome": "Conta antiga", "ativo": False}).json()

    resposta = informar(api, conta_id=conta["id"])

    assert erros_de(resposta) == {
        "conta_id": "Conta inativa não recebe saldos. Reative a conta antes."
    }


# ---------- Observação ----------


def test_observacao_e_opcional_e_vazia_vira_nula(api):
    assert criar(api)["observacao"] is None
    assert criar(api, data_saldo="2026-12-09", observacao="")["observacao"] is None
    assert criar(api, data_saldo="2026-12-08", observacao="   ")["observacao"] is None
    assert criar(api, data_saldo="2026-12-07", observacao=None)["observacao"] is None


def test_observacao_e_limpa(api):
    assert criar(api, observacao="  Saldo   do \n extrato  ")["observacao"] == "Saldo do extrato"


def test_limite_da_observacao(api):
    assert criar(api, observacao="x" * 255)["observacao"] == "x" * 255
    resposta = informar(api, data_saldo="2026-12-09", observacao="y" * 256)
    assert erros_de(resposta)["observacao"] == "Use no máximo 255 caracteres na observação"


@pytest.mark.parametrize("observacao", [5, True, ["x"], {"a": 1}])
def test_observacao_que_nao_e_texto_da_422(api, observacao):
    assert "observacao" in erros_de(informar(api, observacao=observacao))


def test_recusa_caractere_nulo_na_observacao(api):
    assert "observacao" in erros_de(informar(api, observacao="a" + chr(0) + "b"))


def test_unicode_invalido_na_observacao_da_422_e_nao_500(api):
    resposta = api.post(
        "/api/saldos-bancarios",
        content=(
            b'{"conta_id": 1, "data_saldo": "2026-12-10", "valor": "1", "observacao": "\\ud800"}'
        ),
        headers={"content-type": "application/json"},
    )
    assert resposta.status_code == 422


def test_campos_extras_sao_ignorados(api):
    dados = criar(api, id=999, criado_por_id=999, cancelado_em="2000-01-01T00:00:00")

    assert dados["id"] != 999
    assert dados["cancelamento"] is None


def test_corpo_que_nao_e_um_objeto_da_422(api):
    assert api.post("/api/saldos-bancarios", json=["x"]).status_code == 422
    assert api.post("/api/saldos-bancarios", json="x").status_code == 422


# ---------- Um saldo por conta e data ----------


def test_a_mesma_conta_na_mesma_data_da_409(api, db):
    criar(api)
    resposta = informar(api, valor="999.00")

    assert resposta.status_code == 409
    assert "peça ao administrador para cancelá-lo" in resposta.json()["detail"]
    assert len(no_banco(db)) == 1


def test_contas_diferentes_na_mesma_data_sao_independentes(api):
    ids = contas(api)

    assert criar(api, conta_id=ids["principal"])["conta"]["nome"] == "Conta principal"
    assert criar(api, conta_id=ids["mensalidades"])["conta"]["nome"] == "Conta de mensalidades"


def test_a_mesma_conta_em_datas_diferentes_e_independente(api):
    criar(api, data_saldo="2026-11-30")
    criar(api, data_saldo="2026-12-10")

    assert len(listar(api)) == 2


def test_depois_de_cancelar_a_data_pode_ser_informada_de_novo(api):
    errado = criar(api, valor="1.00")
    assert cancelar(api, errado["id"]).status_code == 200

    certo = criar(api, valor="2.00")

    assert certo["id"] != errado["id"]
    assert [s["valor"] for s in listar(api)] == ["2.00", "1.00"]


def test_corrida_entre_dois_pedidos_da_mesma_conta_e_data_vira_409_e_nao_500(api, db, monkeypatch):
    """Os dois passam pela conferência prévia: só o índice único do banco os separa."""
    criar(api)
    monkeypatch.setattr(rota_saldos, "saldo_ja_informado", lambda *args, **kwargs: False)

    resposta = informar(api, valor="7.00")

    assert resposta.status_code == 409
    assert len(no_banco(db)) == 1


def test_outro_erro_de_integridade_nao_e_escondido_como_409(api, monkeypatch):
    def quebra(*args, **kwargs):
        raise IntegrityError("INSERT", {}, Exception("outra_restricao"))

    monkeypatch.setattr(rota_saldos.Session, "commit", quebra, raising=False)
    with pytest.raises(IntegrityError):
        informar(api)


def test_o_banco_recusa_dois_saldos_ativos_da_mesma_conta_e_data(api, db):
    criar(api)
    [primeiro] = no_banco(db)

    with pytest.raises(IntegrityError):
        db.add(
            SaldoBancario(
                conta_id=primeiro.conta_id,
                data_saldo=primeiro.data_saldo,
                valor=Decimal("1"),
                criado_por_id=primeiro.criado_por_id,
            )
        )
        db.flush()
    db.rollback()


# ---------- Cancelar ----------


def test_o_administrador_cancela_com_motivo(api, db):
    criado = criar(api)
    resposta = cancelar(api, criado["id"], "  Valor    digitado \n errado ")

    assert resposta.status_code == 200
    cancelamento = resposta.json()["cancelamento"]
    assert cancelamento["motivo"] == "Valor digitado errado"
    assert cancelamento["cancelado_por"]
    assert cancelamento["cancelado_em"]
    [gravado] = no_banco(db)
    assert gravado.cancelado_em is not None and gravado.cancelado_por_id is not None
    assert gravado.valor == Decimal("1500.00")


def test_o_cancelado_continua_na_lista_com_o_motivo(api):
    criado = criar(api)
    cancelar(api, criado["id"])

    [saldo] = listar(api)

    assert saldo["id"] == criado["id"]
    assert saldo["cancelamento"]["motivo"] == MOTIVO


@pytest.mark.parametrize("motivo", ["", " ", None, "ab", "x" * 256, 5, True, ["x"]])
def test_motivo_invalido_da_422_e_nada_muda(api, db, motivo):
    criado = criar(api)

    assert cancelar(api, criado["id"], motivo).status_code == 422
    assert no_banco(db)[0].cancelado_em is None


def test_mensagens_do_motivo(api):
    criado = criar(api)

    assert erros_de(cancelar(api, criado["id"], ""))["motivo"] == "Informe o motivo"
    assert erros_de(cancelar(api, criado["id"], "ab"))["motivo"] == (
        "Explique o motivo com pelo menos 3 letras"
    )


def test_cancelar_duas_vezes_da_409_e_guarda_o_primeiro_motivo(api):
    criado = criar(api)
    cancelar(api, criado["id"], "Primeiro motivo")

    resposta = cancelar(api, criado["id"], "Segundo motivo")

    assert resposta.status_code == 409
    assert resposta.json()["detail"] == "Este saldo já está cancelado"
    assert listar(api)[0]["cancelamento"]["motivo"] == "Primeiro motivo"


def test_cancelar_o_que_nao_existe_da_404(api):
    resposta = cancelar(api, 999999)

    assert resposta.status_code == 404
    assert resposta.json()["detail"] == "Saldo não encontrado"


@pytest.mark.parametrize("saldo_id", ["0", "-1", "abc", "2147483648"])
def test_id_invalido_da_422(api, saldo_id):
    assert (
        api.patch(f"/api/saldos-bancarios/{saldo_id}/cancelar", json={"motivo": MOTIVO}).status_code
        == 422
    )


def test_so_o_administrador_cancela(api, api_como, db):
    criado = criar(api)

    for perfil in (Perfil.OPERADOR, Perfil.CONSULTA):
        assert cancelar(api_como(perfil), criado["id"]).status_code == 403
    assert no_banco(db)[0].cancelado_em is None


def test_o_perfil_e_conferido_antes_de_procurar_o_saldo(api_como):
    operador = api_como(Perfil.OPERADOR)

    assert cancelar(operador, 999999).status_code == 403
    assert operador.patch("/api/saldos-bancarios/999999/cancelar", json={}).status_code == 403


def test_nada_e_apagado(api, db):
    criado = criar(api)

    # Não existe rota para apagar nem editar um saldo (a rota do id só existe para cancelar)
    caminho = f"/api/saldos-bancarios/{criado['id']}"
    assert api.delete(caminho).status_code in (404, 405)
    assert api.put(caminho, json=corpo(api)).status_code in (404, 405)
    assert api.patch(caminho, json={}).status_code in (404, 405)
    assert api.delete("/api/saldos-bancarios").status_code == 405
    assert len(no_banco(db)) == 1


# ---------- Listar ----------


def test_a_lista_vem_do_dia_mais_recente_para_o_mais_antigo(api):
    criar(api, data_saldo="2026-11-30")
    criar(api, data_saldo="2026-12-10")
    criar(api, data_saldo="2026-12-05")

    assert [s["data_saldo"] for s in listar(api)] == ["2026-12-10", "2026-12-05", "2026-11-30"]


def test_no_mesmo_dia_o_informado_por_ultimo_vem_primeiro(api):
    ids = contas(api)
    criar(api, conta_id=ids["principal"])
    criar(api, conta_id=ids["mensalidades"])

    assert [s["conta"]["nome"] for s in listar(api)] == ["Conta de mensalidades", "Conta principal"]


def test_filtra_por_conta(api):
    ids = contas(api)
    criar(api, conta_id=ids["principal"])
    criar(api, conta_id=ids["mensalidades"], valor="10.00")

    assert [s["valor"] for s in listar(api, conta_id=ids["mensalidades"])] == ["10.00"]


@pytest.mark.parametrize("conta_id", ["0", "-1", "abc", "2147483648"])
def test_filtro_de_conta_invalido_da_422(api, conta_id):
    assert api.get("/api/saldos-bancarios", params={"conta_id": conta_id}).status_code == 422


def test_a_lista_traz_so_os_mais_recentes(api, monkeypatch):
    monkeypatch.setattr(rota_saldos, "LIMITE_DA_LISTA", 2)
    for dia in ("2026-12-01", "2026-12-02", "2026-12-03"):
        criar(api, data_saldo=dia)

    assert [s["data_saldo"] for s in listar(api)] == ["2026-12-03", "2026-12-02"]


def test_listar_nao_faz_uma_consulta_por_saldo(api, db):
    def consultas() -> int:
        total = 0

        def conta(*_):
            nonlocal total
            total += 1

        event.listen(engine, "before_cursor_execute", conta)
        try:
            db.expire_all()
            assert api.get("/api/saldos-bancarios").status_code == 200
        finally:
            event.remove(engine, "before_cursor_execute", conta)
        return total

    criar(api, data_saldo="2026-12-01")
    com_pouco = consultas()
    for dia in range(2, 9):
        criar(api, data_saldo=f"2026-12-0{dia}")
        cancelar(api, listar(api)[0]["id"])
    assert consultas() <= com_pouco


# ---------- Não é um lançamento ----------


def test_informar_o_saldo_nao_mexe_no_caixa_nem_no_resumo(api):
    antes = {rota: api.get(f"/api/{rota}").json() for rota in ("caixa", "resumo", "previsao")}

    criar(api, valor="50000.00")
    criar(api, conta_id=contas(api)["mensalidades"], valor="-20.00")

    depois = {rota: api.get(f"/api/{rota}").json() for rota in ("caixa", "resumo", "previsao")}
    assert depois == antes


# ---------- Perfis e esquema ----------


def test_sem_login_nao_acessa_nada(sem_login):
    assert sem_login.get("/api/saldos-bancarios").status_code == 401
    assert sem_login.post("/api/saldos-bancarios", json={}).status_code == 401
    assert sem_login.patch("/api/saldos-bancarios/1/cancelar", json={}).status_code == 401


@pytest.mark.parametrize("perfil", [Perfil.OPERADOR, Perfil.ADMINISTRADOR])
def test_operador_e_administrador_informam(api, api_como, perfil):
    assert criar(api_como(perfil))["conta"]["nome"] == "Conta principal"


def test_cada_operador_informa_a_conta_que_acompanha(api, api_como):
    ids = contas(api)
    ana, bia = api_como(Perfil.OPERADOR), api_como(Perfil.OPERADOR)

    criar(ana, conta_id=ids["principal"])
    criar(bia, conta_id=ids["mensalidades"])

    assert {s["conta"]["nome"] for s in listar(api)} == {"Conta principal", "Conta de mensalidades"}


@pytest.mark.parametrize("perfil", PERFIS_DO_FINANCEIRO)
def test_todos_os_perfis_veem_a_lista(api, api_como, perfil):
    criar(api)

    assert len(listar(api_como(perfil))) == 1


def test_consulta_so_visualiza(api_como, db):
    consulta = api_como(Perfil.CONSULTA)

    assert informar(consulta).status_code == 403
    assert no_banco(db) == []


def test_o_perfil_e_conferido_antes_de_validar(api_como):
    assert api_como(Perfil.CONSULTA).post("/api/saldos-bancarios", json={}).status_code == 403


def test_usuario_desativado_nao_acessa(api_como, db):
    cliente = api_como(Perfil.OPERADOR)
    db.execute(update(Usuario).where(Usuario.email.like("operador%")).values(ativo=False))
    db.flush()

    assert cliente.get("/api/saldos-bancarios").status_code == 401


def test_os_campos_obrigatorios_constam_no_openapi(api):
    esquema = api.get("/openapi.json").json()["components"]["schemas"]["SaldoEntrada"]
    assert sorted(esquema["required"]) == ["conta_id", "data_saldo", "valor"]
