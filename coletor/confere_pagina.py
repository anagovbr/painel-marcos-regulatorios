# -*- coding: utf-8 -*-
"""Confere se a página no ar está em dia: a hora da última leitura do SAR no painel.json publicado não pode ter mais de
LIMITE_HORAS. Falha (e o workflow abre issue) quando tem.

    python -m coletor.confere_pagina

Pega o que as rodadas sozinhas não acusam: publicação do Pages recusada várias vezes seguidas (a rodada não falha por
isso, porque a seguinte publica de novo), SAR fora do ar por horas (a rodada sem resposta não publica), cron-job.org
parado ou token vencido (aí só a reserva do schedule roda, a cada 4 a 7 horas).
"""
import sys
from datetime import datetime

import requests

from . import boletins as B

URL = "https://anagovbr.github.io/painel-marcos-regulatorios/dados/painel.json"
URL_ESTADO = "https://anagovbr.github.io/painel-marcos-regulatorios/dados/estado.json"
LIMITE_HORAS = 3
# a COMAR publica boletim uma vez por mês e o gov.br recusa os robôs com frequência: só avisa depois de 2 dias sem ler
LIMITE_COMAR_HORAS = 48


def idade_horas(painel, agora):
    return (agora - datetime.fromisoformat(painel["fontes"]["medicao"]["lido_em"])).total_seconds() / 3600


def horas_desde(iso, agora):
    return (agora - datetime.fromisoformat(iso)).total_seconds() / 3600


def comar_em_dia(agora):
    """Falso se a última leitura boa da COMAR (estado.json publicado) passou de LIMITE_COMAR_HORAS. Sem estado.json no
    ar (antes da primeira leitura boa), não acusa nada."""
    r = requests.get(URL_ESTADO, params={"conferido": agora.strftime("%Y%m%d%H%M")}, timeout=60)
    if r.status_code == 404:
        print("estado.json ainda não publicado: leitura da COMAR não conferida")
        return True
    r.raise_for_status()
    quando = r.json()["comar_lida_em"]
    h = horas_desde(quando, agora)
    print(f"COMAR: última leitura boa em {quando} ({h:.1f} h atrás)")
    if h > LIMITE_COMAR_HORAS:
        print(f"::error::A página da COMAR não responde aos robôs há {h:.0f} horas (limite: {LIMITE_COMAR_HORAS} h): "
              f"boletins e termos novos não estão sendo lidos. Veja o log das rodadas do vigia.")
        return False
    return True


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    agora = B.hoje_brasilia()
    r = requests.get(URL, params={"conferido": agora.strftime("%Y%m%d%H%M")}, timeout=60)
    r.raise_for_status()
    p = r.json()
    h = idade_horas(p, agora)
    print(f"página no ar: última leitura em {p['fontes']['medicao']['lido_em']} ({h:.1f} h atrás)")
    if h > LIMITE_HORAS:
        print(f"::error::A página no ar está há {h:.0f} horas sem atualizar (limite: {LIMITE_HORAS} h). Veja se o "
              f"SAR está respondendo aos robôs, se as publicações do Pages estão falhando e se os disparos do "
              f"cron-job.org estão chegando.")
        return 1
    return 0 if comar_em_dia(agora) else 1


if __name__ == "__main__":
    sys.exit(main())
