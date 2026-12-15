"""Classificação do veículo pelo nome do modelo: MOTO, PESADO ou LEVE.

Validado contra os ~720 mil modelos da base (2010-2026). Para corrigir
um caso, acrescente a palavra na lista certa. Tudo usa "palavra inteira",
então "CG" não pega "C180CGI" e "XR" sozinho não pega "PEUGEOT 207 XR".
"""
from __future__ import annotations

import re

from .normalizacao import sem_acento

_MOTO = [
    # genéricos
    r"MOTO", r"MOTOCICLETA", r"MOTONETA", r"CICLOMOTOR", r"SCOOTER", r"TRICICLO", r"QUADRICICLO", r"SUPERMOTO",
    # Honda
    r"CG", r"CB", r"CBR", r"CBX", r"TITAN", r"FAN", r"BIZ", r"POP", r"PCX", r"LEAD", r"ELITE ?1\d{2}",
    r"NXR", r"BROS", r"XRE", r"XR ?\d{3}", r"NX[- ]?4", r"FALCON", r"TORNADO", r"TWISTER", r"HORNET",
    r"SAHARA ?300", r"NX ?-? ?350", r"CRF", r"TRANSALP", r"SH ?\d{3}I?", r"X-?ADV", r"ADV ?\d{3}", r"NC ?7\d0X?",
    r"CITY ?COM", r"SHADOW", r"VT ?\d{3}", r"AFRICA TWIN", r"DREAM", r"C ?100",
    # Yamaha
    r"FAZER", r"YS ?\d{3}", r"FZ ?\d{1,2}", r"YBR", r"FACTOR", r"XTZ", r"LANDER", r"TENERE", r"CROSSER",
    r"NMAX", r"XMAX", r"NEO", r"CRYPTON", r"JOG", r"DT ?\d{3}", r"XJ6", r"MT[- ]?\d{2}",
    r"YZF", r"DRAG ?STAR", r"XVS ?\d{3,4}", r"FLUO", r"RD ?\d{3}", r"RDZ", r"TDM",
    # Suzuki / Kawasaki / outras
    r"YES", r"INTRUDER", r"BURGMAN", r"GSX[- ]?[RS]?[- ]?\d{3,4}\w*", r"GSX-[RS]", r"GSR", r"V-?STROM", r"BANDIT", r"HAYABUSA", r"BOULEVARD",
    r"KATANA ?125", r"NINJA", r"Z ?\d{3,4}", r"ZX-?\d+\w*", r"VERSYS", r"VULCAN", r"KLX", r"ER-?6N",
    r"DAFRA", r"SHINERAY", r"HAOJUE", r"KASINSKI", r"TRAXX", r"SUNDOWN", r"HARLEY", r"DAVIDSON", r"DUCATI",
    r"TRIUMPH", r"KTM", r"DUKE", r"ROYAL ENFIELD", r"KIMCO", r"KYMCO", r"PIAGGIO", r"VESPA", r"BENELLI",
    r"G ?310", r"G ?650 ?GS", r"XT ?\d{3}", r"F ?\d{3} ?(?:GS|R)", r"ZONTES", r"F ?\d{3} ?GS", r"R ?1\d{3} ?(?:GS|RT|R)", r"S ?1000 ?(?:RR|R|XR)", r"C ?400 ?[XG]T",
    r"JET ?\d{2,3}", r"SPEED ?(?:150|400|TRIPLE)", r"SPEED-150", r"NEXT ?\d{3}", r"APACHE", r"SMART ?\d{3}",
]

_PESADO = [
    r"CAMINHAO", r"CAMINHONETE BAU", r"ONIBUS", r"MICRO-?ONIBUS", r"MICROONIBUS", r"CARRETA",
    r"SEMI[- ]?REBOQUE", r"REBOQUE", r"CAVALO MECANICO", r"TRATOR", r"BITREM", r"RODOTREM",
    r"SCANIA", r"IVECO", r"TECTOR", r"STRALIS", r"EUROCARGO", r"ATEGO", r"AXOR", r"ACTROS", r"ACCELO", r"ATRON",
    r"CONSTELLATION", r"WORKER", r"DELIVERY", r"CARGO ?\d{3,4}", r"FORD F[- ]?(?:4000|350|12000|14000)",
    r"VOLVO (?:FH|FM|NH|NL|VM|B ?\d+)", r"FH ?\d{2,3}", r"VM ?\d{3}", r"P ?\d{3}CB", r"[GPR] ?\d{3} ?[A-Z]?\d?X\d",
    r"\d{2}[.-]\d{3}", r"MB ?L? ?\d{4}", r"L ?\d{4}", r"LS ?\d{4}", r"[68] ?X ?[246]T?", r"LINHA [PGRS]", r"[PGRS]-\d{3}", r"[PGRS] ?1\d{2} ?[GHL]A", r"REBOCADOR", r"CABINE LEITO", r"DC1[123]", r"S-WAY", r"XF (?:\(|10\d|FT[ST])", r"CF (?:\(|FA[CS])", r"FH[- ]?1?\d{1,3}", r"FM[- ]\d{2,3}", r"FM \(", r"VM[- ]\d{3}", r"VM \(", r"CARGA SECA", r"TANQUE", r"GRANELEIRO", r"SIDER", r"BASCULANTE", r"CACAMBA", r"BAU FRIGORIFICO", r"PORTA CONTAINER", r"IMPLEMENTO", r"SEMI-?R?REB\.?\w*", r"BAU", r"CARROCERIA", r"INDUSCAR", r"MARCOPOLO", r"BUSSCAR", r"COMIL", r"LIBRELATO", r"RANDON", r"FACCHINI", r"GUERRA",
]

_RE_MOTO = re.compile(r"\b(?:" + "|".join(_MOTO) + r")\b")
_RE_PESADO = re.compile(r"\b(?:" + "|".join(_PESADO) + r")\b")


def classificar(modelo: str | None) -> str:
    m = sem_acento(modelo or "").upper()
    m = re.sub(r"(\d)(CC|I)\b", r"\1 \2", m)  # "125CC" -> "125 CC", "150I" -> "150 I"
    if not m.strip():
        return "LEVE"
    if _RE_PESADO.search(m):
        return "PESADO"
    if _RE_MOTO.search(m):
        return "MOTO"
    return "LEVE"
