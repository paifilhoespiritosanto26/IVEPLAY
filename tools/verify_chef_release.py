"""Read-only check for Chef 1.4.7. Never signs, installs or publishes an APK."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess

PACKAGE = 'com.iveplay.fundador.alertas'
APP = '1:370715519704:android:885cb107ebb973a65e05ad'
CERT = '7674c24ab3ce0bc77174589caac893ad5efff25247210cab5c2f3c0a54b4cec8'


def require(ok, reason):
    if not ok:
        raise SystemExit(reason)


def config(data):
    info = data.get('project_info', {})
    require(info.get('project_id') == 'iveplay' and str(info.get('project_number')) == '370715519704',
            'Projeto Firebase incorreto')
    apps = [c for c in data.get('client', []) if
            c.get('client_info', {}).get('android_client_info', {}).get('package_name') == PACKAGE]
    require(len(apps) == 1 and apps[0]['client_info'].get('mobilesdk_app_id') == APP,
            'Cadastro Firebase do Chef ausente ou incorreto')
    require(any(k.get('current_key') for k in apps[0].get('api_key', [])), 'Configuração incompleta')


def verify(apk, sdk):
    def run(tool, *args):
        return subprocess.check_output([sdk / tool, *args], text=True)

    signers = run('apksigner', 'verify', '--print-certs', apk)
    require(re.findall(r'^Signer #\d+ certificate SHA-256 digest: (\w+)', signers, re.M) == [CERT],
            'Assinatura diferente do Chef Alertas')
    badge = run('aapt', 'dump', 'badging', apk)
    require(f"package: name='{PACKAGE}' versionCode='12' versionName='1.4.7'" in badge
            and 'application-debuggable' not in badge, 'Identidade, versão ou modo incorreto')
    manifest = run('aapt', 'dump', 'xmltree', apk, 'AndroidManifest.xml')
    for name in ('ChefApp', 'FounderMessaging', 'WatchService', 'AlertJob'):
        require('com.iveplay.fundador.' + name in manifest, 'Componente ausente: ' + name)
    resources = run('aapt', 'dump', '--values', 'resources', apk)
    require(APP in resources and 'offline-placeholder' not in resources, 'Firebase incorreto no APK')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--config', type=Path)
    parser.add_argument('--apk', type=Path)
    args = parser.parse_args()
    require(args.config or args.apk, 'Informe --config ou --apk')
    if args.config:
        config(json.loads(args.config.read_text(encoding='utf-8')))
    if args.apk:
        verify(args.apk.resolve(), Path(os.environ['ANDROID_HOME']) / 'build-tools' / '35.0.0')
    print('Verificação concluída para os arquivos informados.')
