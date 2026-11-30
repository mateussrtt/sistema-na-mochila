"""Contas bancárias da associação (RF33): cadastro e edição, só pelo administrador (RN13)."""

from datetime import date

import pytest
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from app.core import tempo
from app.core.acesso import PERFIS_DO_FINANCEIRO
from app.models import ContaBancaria, Perfil, Usuario
from app.routers import contas_bancarias as rota_contas

# As contas que a migração já cadastra
INICIAIS = ["Conta principal", "Conta de mensalidades"]


def corpo(**campos) -> dict:
    return {"nome": "Conta de eventos"} | campos


def cadastrar(cliente, **campos):
    return cliente.post("/api/contas-bancarias", json=corpo(**campos))


def criar(cliente, **campos) -> dict:
    resposta = cadastrar(cliente, **campos)
    assert resposta.status_code == 201, resposta.text
    return resposta.json()


def editar(cliente, conta_id, **campos):
    return cliente.put(f"/api/contas-bancarias/{conta_id}", json=corpo(**campos))


def nomes(cliente, **filtros) -> list[str]:
    resposta = cliente.get("/api/contas-bancarias", params=filtros)
    assert resposta.status_code == 200, resposta.text
    return [c["nome"] for c in resposta.json()]


def erros_de(resposta) -> dict[str, str]:
    assert resposta.status_code == 422, resposta.text
    return {
        str(e["loc"][-1]): e["msg"].removeprefix("Value error, ") for e in resposta.json()["detail"]
    }


def no_banco(db) -> list[str]:
    """Nomes de todas as contas gravadas, inclusive as iniciais."""
    db.expire_all()
    return list(db.scalars(select(ContaBancaria.nome).order_by(ContaBancaria.id)))


# ---------- As contas iniciais ----------


def test_ja_vem_com_as_duas_contas_iniciais_ativas(api):
    contas = api.get("/api/contas-bancarias", params={"situacao": "todos"}).json()

    assert [(c["nome"], c["ativo"]) for c in contas[:2]] == [(n, True) for n in INICIAIS]


def test_a_lista_vem_na_ordem_do_cadastro(api):
    criar(api, nome="Aaa Conta")

    assert nomes(api)[-1] == "Aaa Conta"
    assert nomes(api)[:2] == INICIAIS


# ---------- Cadastrar ----------


def test_cadastra_uma_conta(api, db):
    resposta = cadastrar(api)

    assert resposta.status_code == 201
    assert resposta.json() == {
        "id": resposta.json()["id"],
        "nome": "Conta de eventos",
        "ativo": True,
        "vigente_desde": tempo.hoje().isoformat(),
    }
    assert "Conta de eventos" in no_banco(db)


def test_a_conta_cadastrada_pode_ser_consultada_depois(api):
    criada = criar(api)
    assert api.get(f"/api/contas-bancarias/{criada['id']}").json() == criada


def test_limpa_espacos_do_nome(api):
    assert criar(api, nome="  Conta    de \n eventos  ")["nome"] == "Conta de eventos"


def test_campos_extras_sao_ignorados(api):
    resposta = cadastrar(api, id=999, criado_em="2000-01-01T00:00:00", saldo="10.00")
    assert resposta.status_code == 201
    assert resposta.json()["id"] != 999


def test_cadastra_ja_inativa(api):
    assert criar(api, ativo=False)["ativo"] is False
    assert "Conta de eventos" not in nomes(api)


@pytest.mark.parametrize("nome", ["", " ", "a", None, 5, True, ["x"], {"a": 1}, "x" * 61])
def test_recusa_nome_invalido(api, db, nome):
    antes = no_banco(db)
    assert "nome" in erros_de(cadastrar(api, nome=nome))
    assert no_banco(db) == antes


def test_limites_do_nome(api):
    assert cadastrar(api, nome="ab").status_code == 201
    assert cadastrar(api, nome="x" * 60).status_code == 201
    assert cadastrar(api, nome="y" * 61).status_code == 422


def test_mensagens_do_nome_sao_em_portugues(api):
    assert erros_de(cadastrar(api, nome=""))["nome"] == "Informe o nome da conta"
    assert (
        erros_de(cadastrar(api, nome="a"))["nome"] == "O nome da conta deve ter pelo menos 2 letras"
    )
    assert erros_de(cadastrar(api, nome="x" * 61))["nome"] == (
        "O nome da conta deve ter no máximo 60 caracteres"
    )


def test_nome_sem_o_campo_da_422_em_portugues(api):
    resposta = api.post("/api/contas-bancarias", json={})
    assert erros_de(resposta)["nome"] == "Informe o nome da conta"


def test_recusa_caractere_nulo_no_nome(api):
    assert "nome" in erros_de(cadastrar(api, nome="Conta" + chr(0) + "x"))


@pytest.mark.parametrize("ativo", [0, 1, "no", "false", "sim", None, "", [], {}])
def test_ativo_so_vale_verdadeiro_ou_falso(api, db, ativo):
    antes = no_banco(db)
    assert "ativo" in erros_de(cadastrar(api, ativo=ativo))
    assert no_banco(db) == antes


def test_corpo_que_nao_e_um_objeto_da_422(api):
    assert api.post("/api/contas-bancarias", json=["x"]).status_code == 422
    assert api.post("/api/contas-bancarias", json="x").status_code == 422


# ---------- Nome repetido ----------


def test_nome_repetido_da_409(api, db):
    criar(api)
    resposta = cadastrar(api)

    assert resposta.status_code == 409
    assert resposta.json()["detail"] == "Já existe uma conta com este nome"
    assert no_banco(db).count("Conta de eventos") == 1


@pytest.mark.parametrize("repetido", ["conta principal", "CONTA PRINCIPAL", "  Conta   principal "])
def test_nome_repetido_nao_diferencia_maiusculas_nem_espacos(api, repetido):
    assert cadastrar(api, nome=repetido).status_code == 409


def test_nome_de_conta_inativa_tambem_conta_como_repetido(api):
    criar(api, ativo=False)
    assert cadastrar(api).status_code == 409


def test_corrida_entre_dois_cadastros_do_mesmo_nome_vira_409_e_nao_500(api, db, monkeypatch):
    """Os dois pedidos passam pela conferência prévia: só o índice único do banco os separa."""
    criar(api, nome="Conta de eventos")
    monkeypatch.setattr(rota_contas, "exige_nome_livre", lambda *args, **kwargs: None)

    resposta = cadastrar(api, nome="CONTA DE EVENTOS")

    assert resposta.status_code == 409
    assert [n.lower() for n in no_banco(db)].count("conta de eventos") == 1


def test_corrida_na_edicao_tambem_vira_409(api, db, monkeypatch):
    criar(api, nome="Conta de eventos")
    outra = criar(api, nome="Conta antiga")
    monkeypatch.setattr(rota_contas, "exige_nome_livre", lambda *args, **kwargs: None)

    assert editar(api, outra["id"], nome="conta de eventos").status_code == 409
    assert "Conta antiga" in no_banco(db)


def test_outro_erro_de_integridade_nao_e_escondido_como_409(api, monkeypatch):
    def quebra(*args, **kwargs):
        raise IntegrityError("INSERT", {}, Exception("outra_restricao"))

    monkeypatch.setattr(rota_contas.Session, "commit", quebra, raising=False)
    with pytest.raises(IntegrityError):
        cadastrar(api)


# ---------- Editar, desativar e reativar ----------


def test_edita_o_nome(api, db):
    criada = criar(api)
    resposta = editar(api, criada["id"], nome="Conta nova")

    assert resposta.status_code == 200
    assert resposta.json()["nome"] == "Conta nova"
    assert "Conta de eventos" not in no_banco(db)


def test_salvar_com_o_mesmo_nome_nao_da_conflito(api):
    criada = criar(api)
    assert editar(api, criada["id"]).status_code == 200


def test_editar_para_o_nome_de_outra_da_409_e_nada_muda(api, db):
    criada = criar(api)
    assert editar(api, criada["id"], nome="Conta principal").status_code == 409
    assert "Conta de eventos" in no_banco(db)


def test_pode_renomear_uma_conta_inicial(api):
    principal = api.get("/api/contas-bancarias").json()[0]
    assert editar(api, principal["id"], nome="Banco do Brasil").json()["nome"] == "Banco do Brasil"


def test_desativa_e_reativa(api):
    criada = criar(api)

    assert editar(api, criada["id"], ativo=False).json()["ativo"] is False
    assert "Conta de eventos" not in nomes(api)
    assert editar(api, criada["id"], ativo=True).json()["ativo"] is True
    assert "Conta de eventos" in nomes(api)


@pytest.mark.parametrize("ativo", [0, 1, "no", "off", None, "false"])
def test_ativo_torto_na_edicao_nao_desativa_em_silencio(api, ativo):
    criada = criar(api)
    assert editar(api, criada["id"], ativo=ativo).status_code == 422
    assert api.get(f"/api/contas-bancarias/{criada['id']}").json()["ativo"] is True


@pytest.mark.parametrize("nome", ["", "a", None, "x" * 61])
def test_edicao_com_nome_invalido_da_422_e_nada_muda(api, nome):
    criada = criar(api)
    assert editar(api, criada["id"], nome=nome).status_code == 422
    assert api.get(f"/api/contas-bancarias/{criada['id']}").json()["nome"] == "Conta de eventos"


def test_conta_que_nao_existe_da_404(api):
    assert editar(api, 999999).status_code == 404
    assert api.get("/api/contas-bancarias/999999").status_code == 404
    assert api.get("/api/contas-bancarias/999999").json()["detail"] == "Conta não encontrada"


@pytest.mark.parametrize("conta_id", ["0", "-1", "abc", "2147483648", "99999999999999999999"])
def test_id_invalido_da_422(api, conta_id):
    assert api.get(f"/api/contas-bancarias/{conta_id}").status_code == 422
    assert api.put(f"/api/contas-bancarias/{conta_id}", json=corpo()).status_code == 422


def test_conta_nunca_e_apagada(api, db):
    criada = criar(api)

    assert api.delete(f"/api/contas-bancarias/{criada['id']}").status_code == 405
    assert api.delete("/api/contas-bancarias").status_code == 405
    assert api.patch(f"/api/contas-bancarias/{criada['id']}", json={}).status_code == 405
    assert "Conta de eventos" in no_banco(db)


# ---------- Filtro de situação ----------


def test_a_lista_padrao_so_traz_as_ativas(api):
    criar(api, nome="Conta velha", ativo=False)
    assert "Conta velha" not in nomes(api)


def test_filtra_por_situacao(api):
    criar(api, nome="Conta velha", ativo=False)

    assert "Conta velha" in nomes(api, situacao="inativos")
    assert "Conta principal" not in nomes(api, situacao="inativos")
    assert {"Conta velha", "Conta principal"} <= set(nomes(api, situacao="todos"))
    assert "Conta velha" not in nomes(api, situacao="ativos")


def test_situacao_desconhecida_da_422(api):
    assert api.get("/api/contas-bancarias", params={"situacao": "outra"}).status_code == 422


# ---------- Perfis ----------


def test_sem_login_nao_acessa_nada(sem_login):
    assert sem_login.get("/api/contas-bancarias").status_code == 401
    assert sem_login.get("/api/contas-bancarias/1").status_code == 401
    assert sem_login.post("/api/contas-bancarias", json=corpo()).status_code == 401
    assert sem_login.put("/api/contas-bancarias/1", json=corpo()).status_code == 401


@pytest.mark.parametrize("perfil", PERFIS_DO_FINANCEIRO)
def test_todos_os_perfis_consultam(api, api_como, perfil):
    criada = criar(api)
    cliente = api_como(perfil)

    assert "Conta de eventos" in nomes(cliente)
    assert cliente.get(f"/api/contas-bancarias/{criada['id']}").status_code == 200


@pytest.mark.parametrize("perfil", [Perfil.OPERADOR, Perfil.CONSULTA])
def test_so_o_administrador_cadastra_e_edita(api, api_como, db, perfil):
    criada = criar(api)
    cliente = api_como(perfil)

    assert cadastrar(cliente, nome="Invasora").status_code == 403
    assert editar(cliente, criada["id"], nome="Invadida").status_code == 403
    assert editar(cliente, criada["id"], ativo=False).status_code == 403
    gravados = no_banco(db)
    assert "Conta de eventos" in gravados
    assert "Invasora" not in gravados
    assert "Invadida" not in gravados


def test_o_perfil_e_conferido_antes_de_tudo(api_como):
    """Quem não é administrador não descobre se a conta existe nem se os dados estão certos."""
    operador = api_como(Perfil.OPERADOR)

    assert editar(operador, 999999).status_code == 403
    assert operador.post("/api/contas-bancarias", json={}).status_code == 403


def test_usuario_desativado_nao_acessa(api_como, db):
    cliente = api_como(Perfil.ADMINISTRADOR)
    db.execute(update(Usuario).where(Usuario.email.like("administrador%")).values(ativo=False))
    db.flush()

    assert cliente.get("/api/contas-bancarias").status_code == 401


# ---------- Esquema da API ----------


def test_o_nome_consta_como_obrigatorio_no_openapi(api):
    esquema = api.get("/openapi.json").json()["components"]["schemas"]["ContaEntrada"]
    assert esquema["required"] == ["nome"]


# ---------- Vigência: a conta nova só vale de hoje em diante ----------


def test_as_contas_iniciais_valem_desde_sempre(api):
    lista = api.get("/api/contas-bancarias").json()

    assert [c["vigente_desde"] for c in lista[:2]] == ["2000-01-01", "2000-01-01"]


def test_a_conta_cadastrada_vale_a_partir_do_dia_do_cadastro(api, monkeypatch):
    monkeypatch.setattr(tempo, "hoje", lambda: date(2026, 12, 15))

    assert criar(api)["vigente_desde"] == "2026-12-15"


def test_o_cliente_nao_escolhe_a_vigencia(api, monkeypatch):
    monkeypatch.setattr(tempo, "hoje", lambda: date(2026, 12, 15))

    assert criar(api, vigente_desde="2001-01-01")["vigente_desde"] == "2026-12-15"


def test_renomear_e_desativar_nao_mudam_a_vigencia(api, monkeypatch):
    monkeypatch.setattr(tempo, "hoje", lambda: date(2026, 12, 15))
    criada = criar(api)
    monkeypatch.setattr(tempo, "hoje", lambda: date(2027, 3, 1))

    resposta = api.put(
        f"/api/contas-bancarias/{criada['id']}",
        json={"nome": "Outro nome", "ativo": False, "vigente_desde": "2027-03-01"},
    )

    assert resposta.json()["vigente_desde"] == "2026-12-15"
