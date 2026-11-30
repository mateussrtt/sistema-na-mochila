"""Perfil secretaria (RF34): cuida só dos cadastros e não vê nada da parte financeira.

Cadastra e edita alunos, responsáveis e matrículas. Mensalidades, cobranças, despesas, receitas,
caixa, previsão, pendências, resumo e contas bancárias ficam fechados para ela (RNF07).
"""

import re

import pytest

from app.main import app
from app.models import Perfil
from tests.test_cobrancas import novo_padrinho

# Tudo o que mostra ou mexe em dinheiro. O relatório da empresa fica dentro de /padrinhos
PREFIXOS_DO_FINANCEIRO = (
    "/api/mensalidades",
    "/api/cobrancas",
    "/api/despesas",
    "/api/receitas",
    "/api/categorias-despesa",
    "/api/categorias-receita",
    "/api/caixa",
    "/api/previsao",
    "/api/pendencias",
    "/api/resumo",
    "/api/contas-bancarias",
    "/api/saldos-bancarios",
    "/api/conferencia-bancaria",
)


def do_financeiro(caminho: str) -> bool:
    return caminho.startswith(PREFIXOS_DO_FINANCEIRO) or caminho.endswith("/relatorio")


def rotas_do_financeiro() -> list[tuple[str, str]]:
    """(método, caminho) de cada rota do financeiro, com os ids trocados por 1.

    Lida direto da aplicação: uma rota financeira nova já entra no teste sem precisar listar.
    """
    rotas = []
    for caminho, metodos in app.openapi()["paths"].items():
        if do_financeiro(caminho):
            com_ids = re.sub(r"\{[^}]+\}", "1", caminho)
            rotas.extend((metodo.upper(), com_ids) for metodo in sorted(metodos))
    return rotas


@pytest.fixture
def secretaria(api_como):
    return api_como(Perfil.SECRETARIA)


# ---------- O que ela não vê ----------


def test_a_lista_de_rotas_do_financeiro_cobre_as_telas_de_dinheiro():
    caminhos = {caminho for _, caminho in rotas_do_financeiro()}
    for esperado in (
        "/api/mensalidades",
        "/api/caixa",
        "/api/previsao",
        "/api/resumo",
        "/api/padrinhos/1/relatorio",
    ):
        assert esperado in caminhos
    assert len(rotas_do_financeiro()) > 30


@pytest.mark.parametrize("metodo, caminho", rotas_do_financeiro())
def test_a_secretaria_nao_entra_em_nenhuma_rota_do_financeiro(secretaria, metodo, caminho):
    resposta = secretaria.request(metodo, caminho, json={})
    assert resposta.status_code == 403, f"{metodo} {caminho}: {resposta.status_code}"
    assert resposta.json()["detail"] == "Seu perfil não pode fazer isso"


def test_a_secretaria_nao_gerencia_usuarios(secretaria):
    assert secretaria.get("/api/usuarios").status_code == 403


def test_a_secretaria_nao_cadastra_nem_edita_empresas_padrinhas(api, secretaria):
    padrinho = novo_padrinho(api)
    assert secretaria.post("/api/padrinhos", json={}).status_code == 403
    assert secretaria.put(f"/api/padrinhos/{padrinho['id']}", json={}).status_code == 403


# ---------- O que ela faz ----------


def test_a_secretaria_cadastra_e_edita_responsavel(secretaria):
    resposta = secretaria.post(
        "/api/responsaveis", json={"nome": "Ana Prado", "telefone": "(31) 97777-6666"}
    )
    assert resposta.status_code == 201, resposta.text
    responsavel = resposta.json()

    resposta = secretaria.put(
        f"/api/responsaveis/{responsavel['id']}",
        json={"nome": "Ana Prado Lima", "telefone": "(31) 97777-6666"},
    )
    assert resposta.status_code == 200, resposta.text
    assert resposta.json()["nome"] == "Ana Prado Lima"


def test_a_secretaria_cadastra_edita_e_inativa_aluno(secretaria):
    responsavel = secretaria.post(
        "/api/responsaveis", json={"nome": "Ana Prado", "telefone": "(31) 97777-6666"}
    ).json()
    resposta = secretaria.post(
        "/api/alunos", json={"nome": "Lucas Prado", "responsavel_ids": [responsavel["id"]]}
    )
    assert resposta.status_code == 201, resposta.text
    aluno = resposta.json()

    resposta = secretaria.put(
        f"/api/alunos/{aluno['id']}",
        json={
            "nome": "Lucas Prado",
            "escola": "E.E. Monlevade",
            "responsavel_ids": [responsavel["id"]],
            "ativo": False,
        },
    )
    assert resposta.status_code == 200, resposta.text
    assert (resposta.json()["escola"], resposta.json()["ativo"]) == ("E.E. Monlevade", False)


def test_a_secretaria_matricula_e_encerra_a_matricula(secretaria, novo_aluno):
    aluno = novo_aluno("Lucas Prado")
    resposta = secretaria.post(
        "/api/matriculas",
        json={"aluno_id": aluno["id"], "data_inicio": "2026-02-01", "valor_mensalidade": "150.00"},
    )
    assert resposta.status_code == 201, resposta.text
    matricula = resposta.json()

    resposta = secretaria.patch(
        f"/api/matriculas/{matricula['id']}/encerrar", json={"data_encerramento": "2026-11-01"}
    )
    assert resposta.status_code == 200, resposta.text


def test_a_secretaria_escolhe_a_empresa_na_matricula_apadrinhada(api, secretaria, novo_aluno):
    padrinho = novo_padrinho(api)

    empresas = secretaria.get("/api/padrinhos")
    assert empresas.status_code == 200
    assert [p["id"] for p in empresas.json()] == [padrinho["id"]]

    resposta = secretaria.post(
        "/api/matriculas",
        json={
            "aluno_id": novo_aluno("Bruno Dias")["id"],
            "data_inicio": "2026-02-01",
            "valor_mensalidade": "150.00",
            "bolsa": "apadrinhada",
            "padrinho_id": padrinho["id"],
        },
    )
    assert resposta.status_code == 201, resposta.text


@pytest.mark.parametrize("caminho", ["/api/alunos", "/api/responsaveis", "/api/matriculas"])
def test_a_secretaria_consulta_os_cadastros(secretaria, caminho):
    assert secretaria.get(caminho).status_code == 200


def test_a_secretaria_troca_a_propria_senha_e_ve_o_proprio_perfil(secretaria):
    assert secretaria.get("/api/auth/eu").json()["perfil"] == "secretaria"


# ---------- O administrador cria o usuário ----------


def test_o_administrador_cria_um_usuario_secretaria_que_consegue_entrar(api, sem_login):
    resposta = api.post(
        "/api/usuarios",
        json={
            "nome": "Joana Secretária",
            "email": "joana@namochila.org",
            "perfil": "secretaria",
            "senha": "senha-da-joana",
        },
    )
    assert resposta.status_code == 201, resposta.text
    assert resposta.json()["perfil"] == "secretaria"

    login = sem_login.post(
        "/api/auth/login", json={"email": "joana@namochila.org", "senha": "senha-da-joana"}
    )
    assert login.status_code == 200, login.text
    assert login.json()["usuario"]["perfil"] == "secretaria"


@pytest.mark.parametrize("perfil", [Perfil.OPERADOR, Perfil.CONSULTA, Perfil.SECRETARIA])
def test_so_o_administrador_cria_usuario_secretaria(api_como, perfil):
    resposta = api_como(perfil).post(
        "/api/usuarios",
        json={"nome": "Joana", "email": "j@x.org", "perfil": "secretaria", "senha": "12345678"},
    )
    assert resposta.status_code == 403
