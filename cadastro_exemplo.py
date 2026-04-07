"""
Use este script na Raspberry Pi para descobrir o ID numérico de cada crachá/tag.
Execute: python3 cadastro_exemplo.py
Aproxime a tag do leitor quando solicitado.
"""
import RPi.GPIO as GPIO
from mfrc522 import SimpleMFRC522

reader = SimpleMFRC522()

try:
    print("Aproxime a tag do leitor (Ctrl+C para sair)...")
    while True:
        tid = reader.read_id_no_block()
        if tid is not None:
            print(f"ID da tag (use no dicionário TAGS): {tid}")
            import time
            time.sleep(2)
finally:
    GPIO.cleanup()
