"""Fila da noite da Missy: confere com Whisper as narrações novas (só o que ainda não foi conferido).

Sai 0 quando a conferência termina (aprovados ou não: os reprovados ficam no log para o chat do
APLICATIVO refazer) e 1 só quando o processo cai. Retomável: conferir_stt.py pula o que já conferiu.
"""
import subprocess
import sys
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
LOG = RAIZ / 'ferramentas' / 'narracao' / 'fila_conferir_voz.log'


def main():
    with open(LOG, 'a', encoding='utf-8') as log:
        log.write(f'\n=== {datetime.now():%Y-%m-%d %H:%M} conferência Whisper ===\n')
        log.flush()
        r = subprocess.run([sys.executable.replace('pythonw', 'python'), 'ferramentas/conferir_stt.py',
                            '--stt', 'whisper', '--paralelo', '1'],
                           cwd=RAIZ, stdout=log, stderr=subprocess.STDOUT)
        log.write(f'=== fim, código {r.returncode} (1 = há reprovados, ver acima) ===\n')
    return 0 if r.returncode in (0, 1) else 1


if __name__ == '__main__':
    sys.exit(main())
