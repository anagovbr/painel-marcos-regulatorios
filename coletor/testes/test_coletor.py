# -*- coding: utf-8 -*-
"""Testes do coletor: casos sintéticos das regras e conferência do cadastro real.

    py -m pytest coletor/testes
"""
import csv
from datetime import date, datetime

import pytest

from coletor import atualiza, boletins, cadastro, config
from coletor.fontes import MEDICAO, sar_portal

HOJE = date(2026, 10, 7)


# ---------------------------------------------------------------- fonte: API do portal do SAR
def test_num_trata_ausentes_da_api():
    assert [sar_portal.num(v) for v in ("-", "", "null", None, "45.10", "1.034,5")] == [None, None, None, None, 45.1, None]


def test_data_no_formato_que_a_api_aceita():
    assert sar_portal.data_api(HOJE) == "Wed Oct 07 2026 00:00:00 GMT-0300"


def test_casar_por_nome_dentro_da_uf():
    linhas = {"PB": [{"reservatorio": "EPITÁCIO PESSOA"}, {"reservatorio": "SUMÉ"}],
              "PE": [{"reservatorio": "MÃE D'ÁGUA"}]}
    res = [{"res_id": "12172", "nome_sar": "Epitacio Pessoa", "uf": "PB"}]
    assert sar_portal.casar(res, linhas) == {12172: {"reservatorio": "EPITÁCIO PESSOA"}}


def test_casar_falha_quando_nome_nao_existe_ou_repete():
    linhas = {"PB": [{"reservatorio": "SANTO ANTÔNIO"}, {"reservatorio": "SANTO ANTONIO"}]}
    with pytest.raises(sar_portal.CasamentoFalhou):
        sar_portal.casar([{"res_id": 1, "nome_sar": "SANTO ANTÔNIO", "uf": "PB"}], linhas)
    with pytest.raises(sar_portal.CasamentoFalhou):
        sar_portal.casar([{"res_id": 2, "nome_sar": "INEXISTENTE", "uf": "PB"}], linhas)


def test_medicao_tem_as_chaves_do_contrato():
    m = sar_portal.medicao({"data": "07/10/2026", "volumeUtil": "45.10", "volume": "210.41", "capacidade": "466.53",
                            "cota": "370.68"})
    assert tuple(m) == MEDICAO and m["data"] == HOJE and m["volume_pct"] == 45.1
    assert sar_portal.medicao({"data": "-", "volumeUtil": "-"})["data"] is None


# ---------------------------------------------------------------- montagem do painel.json
def M(dia, pct=50.0):
    return {"data": dia, "volume_pct": pct, "volume_hm3": 1.0, "capacidade_hm3": 2.0, "cota_m": 3.0}


@pytest.mark.parametrize("m,esperado", [
    (None, ["sem_informacao"]),
    ({**M(None)}, ["sem_informacao"]),
    (M(date(2026, 10, 8)), ["data_futura"]),
    (M(date(2026, 9, 1)), ["medicao_antiga"]),
    (M(date(2026, 10, 7), 130.0), ["volume_fora_da_faixa"]),
    (M(date(2026, 10, 7), 103.1), []),
])
def test_alertas(m, esperado):
    assert atualiza.alertas(m, HOJE) == esperado


def test_montar_so_publica_sistemas_no_painel_e_nao_altera_valores():
    sistemas = {s: {k: "" for k in atualiza.CAMPOS_SISTEMA} for s in ("dentro", "fora")}
    res = [{k: "" for k in atualiza.CAMPOS_RESERVATORIO} | {"res_id": i, "sistema": s} for i, s in ((1, "dentro"), (2, "fora"))]
    bol = {"lido_em": "x", "mais_recente": "2026-08", "janela_meses": 2,
           "sistemas": {"dentro": {"no_painel": True, "mes": "2026-08"}, "fora": {"no_painel": False}}}

    class Fonte:
        NOME, URL_PUBLICA = "SAR", "https://www.ana.gov.br/sar/"

    p = atualiza.montar(sistemas, res, bol, {1: M(date(2026, 10, 6), 130.0)}, Fonte, datetime(2026, 10, 7, 12))
    assert [s["id"] for s in p["sistemas"]] == ["dentro"]
    assert len(p["reservatorios"]) == 1
    r = p["reservatorios"][0]
    assert r["medicao"]["volume_pct"] == 130.0 and r["medicao"]["dias"] == 1 and r["alertas"] == ["volume_fora_da_faixa"]


# ---------------------------------------------------------------- cadastro real
def test_cadastro_consistente():
    sis, res = cadastro.sistemas(), cadastro.reservatorios()
    assert len({r["res_id"] for r in res}) == len(res), "código SAR repetido"
    assert {r["sistema"] for r in res} == set(sis), "sistema sem açude ou açude sem sistema"
    slugs = [x for s in sis.values() for x in s["slugs"]]
    assert len(slugs) == len(set(slugs)), "slug em mais de um sistema"
    with open(config.RAIZ / "cadastro" / "slugs_ignorados.csv", encoding="utf-8-sig") as f:
        assert not set(slugs) & {l["slug"] for l in csv.DictReader(f, delimiter=";")}
    for r in res:
        assert r["lat"] and r["lon"] and r["nome_sar"] and r["nome_boletim"], r
    for s in sis.values():
        assert s["pagina_comar"].startswith(config.PAGINA_COMAR + "/alocacao-de-agua/"), s["sistema"]


def test_regra_dos_30_dias_do_sar(monkeypatch):
    monkeypatch.setattr(config, "BUSCA_MEDICAO_ANTERIOR_DIAS", 0)          # só a regra do SAR
    assert atualiza.na_janela(M(date(2026, 9, 7)), HOJE) is not None      # 30 dias: ainda vale
    assert atualiza.na_janela(M(date(2026, 9, 6)), HOJE) is None          # 31 dias: sem informação
    monkeypatch.setattr(config, "BUSCA_MEDICAO_ANTERIOR_DIAS", 365)
    assert atualiza.na_janela(M(date(2026, 8, 22)), HOJE) is not None     # com a busca ligada, mostra com aviso
    assert atualiza.alertas(M(date(2026, 8, 22)), HOJE) == ["medicao_antiga"]


def test_busca_anterior_recua_30_dias_so_para_quem_falta():
    linha = lambda nome, data: {"reservatorio": nome, "data": data, "volumeUtil": "50", "volume": "1", "capacidade": "2", "cota": "3"}
    pedidos = []

    def ler(uf, d, s):
        pedidos.append(d)
        if d == HOJE:
            return [linha("TREMEDAL", "-"), linha("TRUVISCO", "06/10/2026")]
        if d == date(2026, 9, 7):
            return [linha("TREMEDAL", "-"), linha("TRUVISCO", "06/10/2026")]
        return [linha("TREMEDAL", "22/08/2026"), linha("TRUVISCO", "06/09/2026")]

    res = [{"res_id": 1, "nome_sar": "TREMEDAL", "uf": "BA"}, {"res_id": 2, "nome_sar": "TRUVISCO", "uf": "BA"}]
    sem = sar_portal.ultimas_medicoes(res, HOJE, 0, ler)
    assert sem[1]["data"] is None and pedidos == [HOJE]
    pedidos.clear()
    com = sar_portal.ultimas_medicoes(res, HOJE, 365, ler)
    assert com[1]["data"] == date(2026, 8, 22) and com[2]["data"] == date(2026, 10, 6)
    assert pedidos == [HOJE, date(2026, 9, 7), date(2026, 8, 8)]


# ---------------------------------------------------------------- e-mail dos avisos
def test_email_sem_secrets_nao_envia_e_nao_quebra(capsys):
    from coletor import email_aviso
    assert email_aviso.enviar("x", "y", env={}) is False
    assert "faltam os secrets" in capsys.readouterr().out


def test_email_monta_destinatarios():
    from coletor import email_aviso
    env = {"AVISO_SMTP_HOST": "smtp.exemplo", "AVISO_SMTP_USUARIO": "robo@exemplo", "AVISO_SMTP_SENHA": "x",
           "AVISO_PARA": "a@exemplo, b@exemplo"}
    m = email_aviso.mensagem("Assunto", "Corpo", env)
    assert m["To"] == "a@exemplo, b@exemplo" and m["From"] == "robo@exemplo" and m["Subject"] == "Assunto"


def test_api_do_sar_tenta_de_novo_quando_o_servidor_falha(monkeypatch):
    import requests
    monkeypatch.setattr("time.sleep", lambda s: None)

    class R:
        def __init__(self, st):
            self.status_code = st

        def raise_for_status(self):
            if self.status_code >= 400:
                raise requests.HTTPError(str(self.status_code))

        def json(self):
            return [{"reservatorio": "TREMEDAL"}, {"reservatorio": None}]

    class S:
        def __init__(self, respostas):
            self.respostas, self.chamadas = list(respostas), 0

        def get(self, *a, **k):
            self.chamadas += 1
            x = self.respostas.pop(0)
            if isinstance(x, Exception):
                raise x
            return R(x)

    s = S([504, requests.ConnectionError("caiu"), 200])
    assert sar_portal.linhas_uf("BA", HOJE, s) == [{"reservatorio": "TREMEDAL"}] and s.chamadas == 3
    with pytest.raises(requests.HTTPError):
        sar_portal.linhas_uf("BA", HOJE, S([504] * 4))
    with pytest.raises(requests.HTTPError):                     # erro do pedido (4xx) não adianta repetir
        sar_portal.linhas_uf("BA", HOJE, S([400, 200]))


def test_uf_sem_resposta_da_api_fica_fora_e_nenhuma_resposta_derruba(monkeypatch):
    import requests
    linha = {"reservatorio": "TREMEDAL", "data": "06/10/2026", "volumeUtil": "50", "volume": "1", "capacidade": "2",
             "cota": "3"}

    def ler(uf, d, s):
        if uf == "MG":
            raise requests.HTTPError("504 para MG")
        return [linha]

    res = [{"res_id": 1, "nome_sar": "TREMEDAL", "uf": "BA"}, {"res_id": 2, "nome_sar": "BICO DA PEDRA", "uf": "MG"}]
    assert set(sar_portal.ultimas_medicoes(res, HOJE, 0, ler)) == {1}
    with pytest.raises(requests.HTTPError):
        sar_portal.ultimas_medicoes(res[1:], HOJE, 0, ler)


def test_acude_sem_resposta_fica_com_a_medicao_publicada(tmp_path, monkeypatch):
    import json
    p = tmp_path / "painel.json"
    p.write_text(json.dumps({"reservatorios": [
        {"res_id": 2, "medicao": {"data": "2026-10-06", "volume_pct": 40.0, "volume_hm3": 1.0, "capacidade_hm3": 2.0,
                                  "cota_m": 3.0, "dias": 1}},
        {"res_id": 3, "medicao": None}]}), encoding="utf-8")
    monkeypatch.setattr(config, "PAINEL", p)
    assert atualiza.anteriores() == {2: {"data": date(2026, 10, 6), "volume_pct": 40.0, "volume_hm3": 1.0,
                                         "capacidade_hm3": 2.0, "cota_m": 3.0}}


def test_idade_da_pagina_no_ar():
    from coletor import confere_pagina
    from zoneinfo import ZoneInfo
    p = {"fontes": {"medicao": {"lido_em": "2026-10-23T10:20-03:00"}}}
    assert confere_pagina.idade_horas(p, datetime(2026, 10, 23, 13, 50, tzinfo=ZoneInfo("America/Sao_Paulo"))) == 3.5


def test_vigia_sem_resposta_da_comar_segue_e_guarda_o_estado_publicado(monkeypatch, tmp_path):
    import requests
    from coletor import vigia_boletins
    monkeypatch.setattr(config, "ESTADO", tmp_path / "estado.json")

    def cai(args):
        raise requests.ConnectionError("Connection reset by peer")

    class R:
        status_code, text = 200, '{"comar_lida_em": "2026-11-26T10:40-03:00"}\n'

    monkeypatch.setattr(vigia_boletins, "rodada", cai)
    monkeypatch.setattr(vigia_boletins.requests, "get", lambda *a, **k: R())
    assert vigia_boletins.main([]) == 0
    assert "2026-11-26T10:40" in config.ESTADO.read_text(encoding="utf-8")


def test_horas_desde_a_ultima_leitura_da_comar():
    from coletor import confere_pagina
    from zoneinfo import ZoneInfo
    agora = datetime(2026, 11, 28, 12, 40, tzinfo=ZoneInfo("America/Sao_Paulo"))
    assert confere_pagina.horas_desde("2026-11-26T10:40-03:00", agora) == 50


def test_nenhuma_uf_por_queda_da_rede_sobe_sem_resposta_e_4xx_sobe_o_erro(monkeypatch):
    import requests
    from coletor.fontes import SemResposta
    monkeypatch.setattr(sar_portal, "diagnostico_conexao", lambda: ["host IPv4 1.2.3.4: ConnectionRefusedError"])
    res = [{"res_id": 1, "nome_sar": "TREMEDAL", "uf": "BA"}, {"res_id": 2, "nome_sar": "BICO DA PEDRA", "uf": "MG"}]

    def http(st):
        r = requests.Response()
        r.status_code = st
        return requests.HTTPError(str(st), response=r)

    def cai(erros):
        def ler(uf, d, s):
            raise erros[uf]
        return ler

    with pytest.raises(SemResposta):
        sar_portal.ultimas_medicoes(res, HOJE, 0, cai({"BA": requests.ConnectionError("x"), "MG": http(504)}))
    with pytest.raises(requests.HTTPError):                     # API mudou: continua falhando na hora
        sar_portal.ultimas_medicoes(res, HOJE, 0, cai({"BA": http(404), "MG": http(404)}))


def test_diagnostico_mostra_o_erro_de_cada_endereco(monkeypatch):
    import socket
    v4 = (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("177.15.65.132", 443))
    v6 = (socket.AF_INET6, socket.SOCK_STREAM, 6, "", ("2804:301::1", 443, 0, 0))

    class C:
        def __init__(self, familia, *a):
            self.familia = familia

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def settimeout(self, s):
            pass

        def connect(self, destino):
            raise ConnectionRefusedError("recusou") if self.familia == socket.AF_INET else OSError("sem rota")

    monkeypatch.setattr(sar_portal.socket, "getaddrinfo", lambda *a, **k: [v4, v6])
    monkeypatch.setattr(sar_portal.socket, "socket", C)
    a, b = sar_portal.diagnostico_conexao()
    assert "IPv4 177.15.65.132: ConnectionRefusedError" in a and "IPv6 2804:301::1: OSError" in b


def test_sar_fora_do_ar_nao_falha_nem_grava(tmp_path, monkeypatch):
    from coletor.fontes import SemResposta
    painel, out = tmp_path / "painel.json", tmp_path / "saida"
    painel.write_text("como estava", encoding="utf-8")
    monkeypatch.setattr(config, "PAINEL", painel)
    monkeypatch.setenv("GITHUB_OUTPUT", str(out))

    def cai(*a, **k):
        raise SemResposta("nenhuma UF respondeu")

    monkeypatch.setattr(sar_portal, "ultimas_medicoes", cai)
    assert atualiza.main([]) == 0
    assert painel.read_text(encoding="utf-8") == "como estava"
    assert out.read_text(encoding="utf-8").split() == ["leu=false", "mudou=false"]
