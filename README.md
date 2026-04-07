# Tag Verification — Sala segura (estúdio de games)

Sistema de **controle de acesso** com **Raspberry Pi**, leitor **RFID RC522 (MFRC522)**, **LEDs** (verde/vermelho), **buzzer** opcional e **registro em CSV** para análise com Pandas.

Projeto acadêmico: cenário de uma sala de segurança em estúdio de games, com personagens sob NDA — controle de quem entra, tempo na sala e tentativas não autorizadas ou de invasão.

---

## Sumário

- [Funcionalidades](#funcionalidades)
- [Hardware](#hardware)
- [Requisitos de software](#requisitos-de-software)
- [Instalação](#instalação)
- [Configuração](#configuração)
- [Como executar](#como-executar)
- [Interface web (Flask)](#interface-web-flask)
- [Cenários implementados](#cenários-implementados)
- [Relatório e CSV](#relatório-e-csv)
- [Estrutura do repositório](#estrutura-do-repositório)

---

## Funcionalidades

| Área | Descrição |
|------|-----------|
| **RFID** | Leitura de tags em loop não bloqueante (`read_id_no_block`) |
| **Autorizados** | Entrada/saída alternadas; primeira visita do dia vs. retorno no mesmo dia |
| **Sem permissão** | Funcionário cadastrado sem acesso à sala — LED vermelho e registro |
| **Invasão** | Tag desconhecida — LED vermelho piscando + contagem de tentativas |
| **Tempo na sala** | Soma do tempo entre entrada e saída por pessoa |
| **Relatório** | Terminal (`Ctrl+C`) ou painel na **interface web** |
| **Bônus** | Buzzer com padrões distintos por tipo de evento; log em `.csv` com cabeçalho para `pandas.read_csv()` |

---

## Hardware

### Raspberry Pi + módulo RC522 (SPI padrão)

| RC522 | Raspberry Pi (físico) | GPIO (BCM) |
|-------|------------------------|------------|
| 3.3V | Pino 1 | — |
| GND | Pino 6 | — |
| MOSI | Pino 19 | GPIO10 |
| MISO | Pino 21 | GPIO9 |
| SCK | Pino 23 | GPIO11 |
| SDA (SS) | Pino 24 | GPIO8 (CE0) |
| RST | Pino 22 | **GPIO25** |

Ative o **SPI** em `sudo raspi-config` → *Interface Options* → **SPI**.

### LEDs e buzzer (padrão no código)

| Componente | GPIO (BCM) | Pino físico (referência) |
|------------|------------|---------------------------|
| LED verde | 17 | 11 |
| LED vermelho | 27 | 13 |
| Buzzer (PWM) | 22 | 15 |

> **Atenção:** o **RST** do RC522 usa o **pino físico 22** (**GPIO 25**). O buzzer no código usa **GPIO 22 (BCM)** = **pino físico 15** — não são o mesmo pino.

Resistores em série com os LEDs (~220 Ω) são recomendados.

---

## Requisitos de software

- Raspberry Pi OS (ou compatível) com **Python 3.9+** (testado com 3.11)
- Bibliotecas: `RPi.GPIO`, `spidev`, `mfrc522` (ver `requirements.txt`)

---

## Instalação

```bash
cd trabrafatag
sudo apt update
sudo apt install -y python3-venv python3-pip
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
```

---

## Configuração

1. Descubra o **ID numérico** de cada tag:

   ```bash
   source .venv/bin/activate
   python3 cadastro_exemplo.py
   ```

2. Edite o dicionário **`TAGS`** em `acesso_sala.py`:

   ```python
   TAGS: Dict[int, Cadastro] = {
       SEU_ID_AQUI: Cadastro("Nome", TipoTag.AUTORIZADO),
       OUTRO_ID: Cadastro("Visitante", TipoTag.CONHECIDO_SEM_ACESSO),
   }
   ```

   - `TipoTag.AUTORIZADO` — pode entrar (entrada/saída alternadas).
   - `TipoTag.CONHECIDO_SEM_ACESSO` — reconhecido, mas sem permissão para esta sala.

3. Ajuste **`PIN_LED_VERDE`**, **`PIN_LED_VERMELHO`** e **`PIN_BUZZER`** se sua fiação for diferente. Para desligar o buzzer: `PIN_BUZZER = None`.

---

## Como executar

```bash
cd trabrafatag
source .venv/bin/activate
python3 acesso_sala.py
```

- Aproxime o crachá do leitor.
- **`Ctrl+C`**: encerra, exibe o **relatório final** no terminal e grava **`relatorio_sessao_*.csv`** (resumo).

Se houver erro de permissão em GPIO:

```bash
sudo .venv/bin/python3 acesso_sala.py
```

(ou adicione o usuário ao grupo `gpio` e faça login de novo.)

---

## Interface web (Flask)

Página simples no navegador: log de eventos em tempo quase real e resumo (tempos, tentativas, invasões).

```bash
cd trabrafatag
source .venv/bin/activate
pip install -r requirements.txt   # inclui Flask
python3 app.py
```

No **mesmo Wi-Fi** da Pi, abra no celular ou PC:

`http://<IP_DA_RASPBERRY>:5000`

Ex.: `http://10.1.24.69:5000`

- **Parar leituras** — encerra o loop e libera o GPIO; em segundos aparece no painel a mensagem com o caminho do **`relatorio_sessao_*.csv`** (resumo da sessão).
- **Reiniciar leituras** — sobe o leitor de novo sem fechar o processo.
- **Ctrl+C** no terminal onde roda `app.py` — encerra o servidor e grava outro **`relatorio_sessao_*.csv`** com o resumo atual.

> Em laboratório, o firewall da rede pode bloquear a porta 5000 entre aparelhos; teste primeiro no próprio navegador da Pi (`http://127.0.0.1:5000`) ou use `hostname -I` para confirmar o IP.

---

## Cenários implementados

| Situação | Mensagem / ação |
|----------|------------------|
| Autorizado — 1ª entrada do dia | `Bem-vindo, {nome}` + LED verde 5 s + buzzer (entrada) |
| Autorizado — nova entrada no mesmo dia | `Bem-vindo de volta, {nome}` + verde 5 s + buzzer |
| Saída (mesma tag autorizada) | `Saída registrada, {nome}.` + verde 2 s |
| Conhecido sem acesso | `Você não tem acesso a este projeto, {nome}` + vermelho 5 s + buzzer |
| Tag desconhecida | `Identificação não encontrada!` + vermelho pisca 10× + buzzer “alarme” |

---

## Relatório e CSV

São dois arquivos diferentes:

### 1. `logs_acesso.csv` — log de eventos (durante o uso)

Cada leitura relevante gera uma linha enquanto o programa roda.

Colunas: `timestamp_iso`, `evento`, `tag_id`, `nome`, `detalhe`

```python
import pandas as pd
df = pd.read_csv("logs_acesso.csv")
```

### 2. `relatorio_sessao_YYYYMMDD_HHMMSS.csv` — resumo ao parar

Gerado automaticamente quando:

- você usa **`Ctrl+C`** ao rodar `acesso_sala.py` (depois do texto do relatório no terminal), ou
- na **interface web**: ao clicar **Parar leituras** (mensagem no painel com o caminho), ou ao encerrar o `app.py` com **Ctrl+C**.

Contém o consolidado da sessão: tempo total na sala por pessoa, tentativas sem autorização por nome e total de invasões.

Colunas: `timestamp_fim_sessao`, `tipo`, `nome`, `valor`, `unidade`

- `tipo` pode ser `TEMPO_NA_SALA`, `TENTATIVA_NAO_AUTORIZADA` ou `INVASOES_TOTAL`.

```python
import pandas as pd
df = pd.read_csv("relatorio_sessao_20260406_213000.csv")  # use o nome gerado
```

---

## Estrutura do repositório

```
trabrafatag/
├── README.md
├── requirements.txt
├── app.py               # Servidor web (Flask)
├── templates/
│   └── index.html       # Página do painel
├── acesso_sala.py       # Lógica RFID + GPIO + CSV
└── cadastro_exemplo.py  # Utilitário para ler IDs das tags
```

---

## Licença

Uso educacional. Adapte e cite conforme a política da sua instituição.

---

**Autor:** Augusto Godoy · Repositório: [github.com/AugustoGodoy/tagverification](https://github.com/AugustoGodoy/tagverification)
