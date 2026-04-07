#!/usr/bin/env python3
"""
Controle de acesso — sala segura (estúdio de games).
Raspberry Pi + MFRC522 + LEDs + buzzer (opcional bônus).

RC522 (montagem alinhada ao SPI padrão — igual à sua foto):
  3.3V → pino físico 1    |  GND → pino físico 6
  MOSI → pino 19 (GPIO10) |  MISO → pino 21 (GPIO9)
  SCK  → pino 23 (GPIO11) |  SDA/SS → pino 24 (GPIO8, CE0)
  RST  → pino físico 22 (GPIO 25, não confundir com “GPIO 22”)

No código usamos BCM: SimpleMFRC522() já espera CE0 + RST=25 — compatível.

LEDs e buzzer (não use GPIO 8,9,10,11,25 — ocupados pelo RC522):
  LED verde:   GPIO 17 (pino físico 11)
  LED vermelho: GPIO 27 (pino físico 13)
  Buzzer:      GPIO 22 (pino físico 15) — é BCM “22”, diferente do fio RST no pino físico 22

Ajuste PIN_* abaixo se seus LEDs/buzzer estiverem em outros GPIOs.
"""
from __future__ import annotations

import csv
import signal
import sys
import time
from dataclasses import dataclass, field
from datetime import date, datetime
from enum import Enum
from pathlib import Path
from typing import Callable, Dict, Optional

import RPi.GPIO as GPIO
from mfrc522 import SimpleMFRC522


# --- Configuração de hardware ---
PIN_LED_VERDE = 17
PIN_LED_VERMELHO = 27
PIN_BUZZER = 22  # Bônus: defina None para desabilitar buzzer

# Arquivo CSV para análise no Pandas (bônus)
CSV_LOG_PATH = Path(__file__).resolve().parent / "logs_acesso.csv"


class TipoTag(Enum):
    AUTORIZADO = "autorizado"
    CONHECIDO_SEM_ACESSO = "sem_acesso"
    DESCONHECIDO = "desconhecido"


@dataclass
class Cadastro:
    nome: str
    tipo: TipoTag


# --- Preencha com os IDs lidos por cadastro_exemplo.py ---
TAGS: Dict[int, Cadastro] = {
    483700839212: Cadastro("Augusto", TipoTag.AUTORIZADO),
    # 111222333: Cadastro("Visitante sem acesso", TipoTag.CONHECIDO_SEM_ACESSO),
}

@dataclass
class EstadoAutorizado:
    dentro: bool = False
    entrada_atual: Optional[datetime] = None
    entradas_hoje: int = 0
    dia_contagem: Optional[date] = None


@dataclass
class Relatorio:
    tempo_na_sala_seg: Dict[str, float] = field(default_factory=dict)
    tentativas_nao_autorizado: Dict[str, int] = field(default_factory=dict)
    tentativas_invasao: int = 0

    def adicionar_tempo(self, nome: str, segundos: float) -> None:
        self.tempo_na_sala_seg[nome] = self.tempo_na_sala_seg.get(nome, 0.0) + segundos

    def registrar_nao_autorizado(self, nome: str) -> None:
        self.tentativas_nao_autorizado[nome] = (
            self.tentativas_nao_autorizado.get(nome, 0) + 1
        )

    def registrar_invasao(self) -> None:
        self.tentativas_invasao += 1


def garantir_csv_com_cabecalho(caminho: Path) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    if not caminho.exists():
        with caminho.open("w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(
                [
                    "timestamp_iso",
                    "evento",
                    "tag_id",
                    "nome",
                    "detalhe",
                ]
            )


def log_csv(
    caminho: Path,
    evento: str,
    tag_id: Optional[int],
    nome: str,
    detalhe: str = "",
) -> None:
    garantir_csv_com_cabecalho(caminho)
    with caminho.open("a", newline="", encoding="utf-8") as f:
        csv.writer(f).writerow(
            [
                datetime.now().isoformat(timespec="seconds"),
                evento,
                tag_id if tag_id is not None else "",
                nome,
                detalhe,
            ]
        )


def setup_gpio() -> None:
    GPIO.setmode(GPIO.BCM)
    GPIO.setwarnings(False)
    GPIO.setup(PIN_LED_VERDE, GPIO.OUT)
    GPIO.setup(PIN_LED_VERMELHO, GPIO.OUT)
    GPIO.output(PIN_LED_VERDE, GPIO.LOW)
    GPIO.output(PIN_LED_VERMELHO, GPIO.LOW)
    if PIN_BUZZER is not None:
        GPIO.setup(PIN_BUZZER, GPIO.OUT)


def led_verde(segundos: float) -> None:
    GPIO.output(PIN_LED_VERDE, GPIO.HIGH)
    time.sleep(segundos)
    GPIO.output(PIN_LED_VERDE, GPIO.LOW)


def led_vermelho(segundos: float) -> None:
    GPIO.output(PIN_LED_VERMELHO, GPIO.HIGH)
    time.sleep(segundos)
    GPIO.output(PIN_LED_VERMELHO, GPIO.LOW)


def led_vermelho_piscar(vezes: int, on: float = 0.2, off: float = 0.2) -> None:
    for _ in range(vezes):
        GPIO.output(PIN_LED_VERMELHO, GPIO.HIGH)
        time.sleep(on)
        GPIO.output(PIN_LED_VERMELHO, GPIO.LOW)
        time.sleep(off)


def buzzer_autorizado() -> None:
    """Bônus: padrão curto e agudo (entrada autorizada)."""
    if PIN_BUZZER is None:
        return
    pwm = GPIO.PWM(PIN_BUZZER, 2000)
    pwm.start(50)
    for _ in range(3):
        time.sleep(0.08)
        pwm.ChangeFrequency(2500)
        time.sleep(0.08)
        pwm.ChangeFrequency(2000)
    pwm.stop()


def buzzer_nao_autorizado() -> None:
    """Bônus: tom mais grave e longo."""
    if PIN_BUZZER is None:
        return
    pwm = GPIO.PWM(PIN_BUZZER, 400)
    pwm.start(60)
    time.sleep(0.6)
    pwm.stop()


def buzzer_invasao() -> None:
    """Bônus: alarme rápido."""
    if PIN_BUZZER is None:
        return
    pwm = GPIO.PWM(PIN_BUZZER, 1500)
    pwm.start(50)
    for _ in range(8):
        pwm.ChangeFrequency(1800)
        time.sleep(0.06)
        pwm.ChangeFrequency(800)
        time.sleep(0.06)
    pwm.stop()


def reset_dia_se_necessario(est: EstadoAutorizado) -> None:
    hoje = date.today()
    if est.dia_contagem != hoje:
        est.entradas_hoje = 0
        est.dia_contagem = hoje


def relatorio_para_dict(r: Relatorio) -> dict:
    return {
        "tempo_na_sala_seg": dict(r.tempo_na_sala_seg),
        "tentativas_nao_autorizado": dict(r.tentativas_nao_autorizado),
        "tentativas_invasao": r.tentativas_invasao,
    }


def escrever_relatorio_sessao_csv(
    relatorio: Relatorio,
    caminho: Optional[Path] = None,
) -> Path:
    """
    Grava resumo da sessão em CSV (Pandas-friendly), distinto do log de eventos.
    """
    if caminho is None:
        caminho = (
            CSV_LOG_PATH.parent
            / datetime.now().strftime("relatorio_sessao_%Y%m%d_%H%M%S.csv")
        )
    else:
        caminho = Path(caminho)

    caminho.parent.mkdir(parents=True, exist_ok=True)
    fim = datetime.now().isoformat(timespec="seconds")

    with caminho.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(
            ["timestamp_fim_sessao", "tipo", "nome", "valor", "unidade"],
        )
        for nome, seg in sorted(relatorio.tempo_na_sala_seg.items()):
            w.writerow([fim, "TEMPO_NA_SALA", nome, f"{seg:.2f}", "segundos"])
        for nome, q in sorted(relatorio.tentativas_nao_autorizado.items()):
            w.writerow([fim, "TENTATIVA_NAO_AUTORIZADA", nome, str(q), "vezes"])
        w.writerow(
            [
                fim,
                "INVASOES_TOTAL",
                "",
                str(relatorio.tentativas_invasao),
                "vezes",
            ],
        )

    return caminho.resolve()


def imprimir_relatorio(relatorio: Relatorio) -> None:
    print("\n========== RELATÓRIO FINAL ==========")
    print("\n--- Tempo total na sala (hoje, por funcionário) ---")
    if relatorio.tempo_na_sala_seg:
        for n, s in sorted(relatorio.tempo_na_sala_seg.items()):
            m, sec = divmod(int(s), 60)
            h, m = divmod(m, 60)
            print(f"  {n}: {h}h {m}min {sec}s ({s:.0f} s)")
    else:
        print("  (nenhuma sessão completa registrada)")

    print("\n--- Tentativas sem autorização (nome → quantidade) ---")
    if relatorio.tentativas_nao_autorizado:
        for n, c in sorted(relatorio.tentativas_nao_autorizado.items()):
            print(f"  {n}: {c}")
    else:
        print("  (nenhuma)")

    print(
        f"\n--- Tentativas de invasão (tag desconhecida): "
        f"{relatorio.tentativas_invasao}"
    )
    print(f"\nLog CSV (Pandas): {CSV_LOG_PATH}")
    print("=====================================\n")


def run_access_monitor(
    on_message: Callable[[str], None],
    should_stop: Callable[[], bool],
    relatorio: Relatorio,
) -> None:
    """
    Loop principal de leitura RFID. Chama on_message para cada linha de log.
    should_stop() True encerra o loop e faz GPIO.cleanup().
    """
    if not TAGS:
        raise ValueError(
            "Configure TAGS em acesso_sala.py (use cadastro_exemplo.py para IDs)."
        )

    setup_gpio()
    leitor = SimpleMFRC522()
    estados: Dict[str, EstadoAutorizado] = {}

    try:
        on_message("Sistema iniciado. Aproxime o crachá no leitor.")
        while not should_stop():
            tag_id = leitor.read_id_no_block()
            if tag_id is None:
                time.sleep(0.15)
                continue

            cad = buscar_cadastro(tag_id)

            if cad is None:
                on_message(
                    f"Identificação não encontrada! ID lido: {tag_id!r} "
                    f"(cadastre esse número em TAGS em acesso_sala.py)"
                )
                relatorio.registrar_invasao()
                log_csv(CSV_LOG_PATH, "INVASAO", tag_id, "", "tag_desconhecida")
                buzzer_invasao()
                led_vermelho_piscar(10)
                time.sleep(2)
                continue

            nome = cad.nome

            if cad.tipo == TipoTag.CONHECIDO_SEM_ACESSO:
                on_message(f"Você não tem acesso a este projeto, {nome}")
                relatorio.registrar_nao_autorizado(nome)
                log_csv(
                    CSV_LOG_PATH,
                    "TENTATIVA_NAO_AUTORIZADA",
                    tag_id,
                    nome,
                    "conhecido_sem_permissao",
                )
                buzzer_nao_autorizado()
                led_vermelho(5)
                time.sleep(2)
                continue

            est = estados.setdefault(nome, EstadoAutorizado())
            reset_dia_se_necessario(est)

            if est.dentro:
                agora = datetime.now()
                if est.entrada_atual:
                    delta = (agora - est.entrada_atual).total_seconds()
                    relatorio.adicionar_tempo(nome, delta)
                    log_csv(
                        CSV_LOG_PATH,
                        "SAIDA",
                        tag_id,
                        nome,
                        f"duracao_sessao_s={delta:.1f}",
                    )
                est.dentro = False
                est.entrada_atual = None
                on_message(f"Saída registrada, {nome}.")
                led_verde(2)
            else:
                est.entradas_hoje += 1
                if est.entradas_hoje == 1:
                    on_message(f"Bem-vindo, {nome}")
                    log_csv(CSV_LOG_PATH, "ENTRADA", tag_id, nome, "primeira_do_dia")
                else:
                    on_message(f"Bem-vindo de volta, {nome}")
                    log_csv(
                        CSV_LOG_PATH,
                        "ENTRADA",
                        tag_id,
                        nome,
                        "retorno_mesmo_dia",
                    )
                est.dentro = True
                est.entrada_atual = datetime.now()
                buzzer_autorizado()
                led_verde(5)

            time.sleep(2)
    finally:
        GPIO.cleanup()
        on_message("Leituras encerradas (GPIO liberado). Reinicie o app para ler de novo.")


def main() -> None:
    if not TAGS:
        print(
            "Configure o dicionário TAGS em acesso_sala.py com os IDs das tags "
            "(use cadastro_exemplo.py para ler cada ID)."
        )
        sys.exit(1)

    relatorio = Relatorio()
    rodando = True

    def encerrar(_sig=None, _frame=None) -> None:
        nonlocal rodando
        rodando = False

    signal.signal(signal.SIGINT, encerrar)
    signal.signal(signal.SIGTERM, encerrar)
    print("Dica: Ctrl+C encerra e mostra o relatório no terminal.")

    try:
        run_access_monitor(print, lambda: not rodando, relatorio)
    except ValueError as e:
        print(e)
        sys.exit(1)

    imprimir_relatorio(relatorio)
    try:
        p = escrever_relatorio_sessao_csv(relatorio)
        print(f"Relatório da sessão (resumo CSV): {p}")
    except OSError as e:
        print(f"Não foi possível gravar relatório CSV: {e}")


if __name__ == "__main__":
    main()
