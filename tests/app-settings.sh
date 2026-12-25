#!/usr/bin/env bash
# tests/app-settings.sh: the app settings contract of this package (protocol v2; Woow_cockpit app-settings/README.md),
# run the way the Cockpit page runs it (python3 -I scripts/settings.py <verb>, as the app's owner) against a
# throw-away home directory. systemctl, systemd-run and podman are PATH shims: nothing here touches the real systemd,
# Podman, the installed app or the owner's home directory. Needs bash, python3 (3.8+) and sha256sum only.
#
#   - scripts/lib/woow_app_settings.py is the pinned engine 2.0.7 byte for byte, scripts/settings.py the unchanged
#     stub (Woow_cockpit app-settings/VERSIONS);
#   - config/settings.json passes the engine's validation: get on a fresh home whose env file is the example, every
#     field reads back its default without a "problem", secrets only as {"set": false};
#   - apply checks values, stores them (env files stay 0600, other lines kept) and hands the run to exactly one
#     transient unit (systemd-run argv); a runtime field try-restarts only its declared, running units;
#   - secrets never reach stdout, argv, the status files or the log;
#   - doc guide/changelog serve the package's documents.
# Hermes: the provider keys can be cleared (the hermes.env line goes; 03-woow-dotenv then removes the copy it wrote
# in /opt/data/.env, tests/test-dotenv-clear.py); the
# public URL writes HERMES_DASHBOARD_PUBLIC_URL and HERMES_BASE_URL together and only as an exact origin; env_vars
# lives in ~/.config/hermes/hermes-extra.env, the unit's second EnvironmentFile=, and refuses every name the unit,
# the image or the package sets; install.sh writes package-dir and creates that file (hermes_settings_files).
# shellcheck source-path=SCRIPTDIR
set -euo pipefail
REPO=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)
cd "$REPO"

# Woow_cockpit app-settings/VERSIONS, engine 2.0.7. Upgrading the engine = copy both files again and change both lines.
ENGINE_SHA256=df31a3bc955a40f305a5c323d9d5bb94cfd4d73641ae2f12ff4aeaa935d3b530
STUB_SHA256=5c7bd0a37490c10aa7caccb4b031130f44470ad69c2fc964aa977aef7e020ee7
printf '%s  %s\n' "$ENGINE_SHA256" scripts/lib/woow_app_settings.py "$STUB_SHA256" scripts/settings.py |
  sha256sum -c --quiet -
grep -qx "ENGINE_VERSION = '2.0.7'" scripts/lib/woow_app_settings.py
echo 'app-settings: ok: engine 2.0.7 and scripts/settings.py match the pinned engine and stub'

python3 -I - "$REPO" <<'PY'
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile

REPO = Path(sys.argv[1])
MANIFEST = json.loads((REPO / 'config/settings.json').read_text(encoding='utf-8'))
APP = MANIFEST['app']
QUADLET_APP = MANIFEST.get('quadlet_app', APP)
ENV_REL = MANIFEST['env_file']

# ---- this package ---------------------------------------------------------------------------------------------
ENV_EXAMPLE = REPO / 'config/hermes.env.example'
EXTRA_REL = '.config/hermes/hermes-extra.env'
EXTRA_FILES = {EXTRA_REL: '# created by install.sh (hermes_settings_files)\n'}  # files install.sh creates
FIELDS = ['minimax_api_key', 'openrouter_api_key', 'litellm_api_key', 'github_token', 'public_url', 'env_vars']
ACTIONS = []
# One change per apply mode the package uses: (set, confirm, env lines expected afterwards in <file>).
INSTALL_CHANGE = None
RUNTIME_CHANGES = [
    ({'env_vars': [{'name': 'MCP_EXAMPLE_ENDPOINT', 'value': 'https://mcp.example.com/sse'}]}, [],
     {EXTRA_REL: ['MCP_EXAMPLE_ENDPOINT=https://mcp.example.com/sse']}),
    ({'public_url': 'https://hermes.example.com'}, ['public_url'],
     {ENV_REL: ['HERMES_DASHBOARD_PUBLIC_URL=https://hermes.example.com', 'HERMES_BASE_URL=https://hermes.example.com']}),
]
SECRET_FIELD = 'minimax_api_key'          # a password field stored in an env file
RESERVED_ENV = 'API_SERVER_KEY'           # a name the env_list must refuse (None: no env_list)
BAD_VALUE = ('public_url', 'https://hermes.example.com/hermes', 'pattern')  # (field, value, refusal code)
ACTION = None
# ----------------------------------------------------------------------------------------------------------------

SHIM = r'''#!/usr/bin/python3 -I
"""systemctl, systemd-run, podman and git (symlinked under each name): appends each call to $SHIM_LOG (argv only,
never stdin) and answers from $SHIM_STATE. systemd-run runs the unit's command at once when state systemd_run is
"exec", else it only records it."""
import json, os, subprocess, sys
tool, args = os.path.basename(sys.argv[0]), sys.argv[1:]
with open(os.environ['SHIM_STATE'], encoding='utf-8') as handle:
    state = json.load(handle)


def record(**extra):
    with open(os.environ['SHIM_LOG'], 'a', encoding='utf-8') as handle:
        handle.write(json.dumps({'tool': tool, 'argv': args, **extra}) + '\n')


def save():
    with open(os.environ['SHIM_STATE'], 'w', encoding='utf-8') as handle:
        json.dump(state, handle)


if tool == 'systemctl':
    words = [word for word in args if word != '--user']
    record()
    if words[0] == 'is-active':
        sys.exit(0 if words[-1] in state.get('active', []) else 3)
    if words[0] == 'show':
        if '--property=LoadState' in words and '--property=ActiveState' in words:
            if state.get('show_exit'):
                sys.exit(state['show_exit'])
            unit = words[1]
            active = unit in state.get('active', [])
            print('LoadState=' + ('loaded' if active else 'not-found'))
            print('ActiveState=' + ('active' if active else 'inactive'))
            sys.exit(0)
        prop = next(word.split('=', 1)[1] for word in words if word.startswith('--property='))
        if prop == 'LoadState':
            print('loaded' if words[-1] in state.get('loaded', []) else 'not-found')
        else:
            print('active' if words[-1] in state.get('running', []) else 'inactive')
    sys.exit(0)
if tool == 'systemd-run':
    record()
    if state.get('systemd_run') == 'exec':
        with open(os.environ['SHIM_RUN_OUT'], 'a', encoding='utf-8') as out:
            subprocess.run(args[args.index('--') + 1:], stdin=subprocess.DEVNULL, stdout=out, stderr=out)
    sys.exit(0)
if tool == 'podman':
    secrets = state.setdefault('secrets', {})
    if args[:2] == ['secret', 'create']:
        record(stdin_bytes=len(sys.stdin.read()))
        secrets[args[-2]] = dict(args[i + 1].split('=', 1) for i, word in enumerate(args) if word == '--label')
        save()
        sys.exit(0)
    record()
    if args[:2] == ['secret', 'inspect']:
        if args[-1] not in secrets:
            print('Error: no secret with name or id: no such secret', file=sys.stderr)
            sys.exit(125)
        print(json.dumps([{'Spec': {'Name': args[-1], 'Labels': secrets[args[-1]]}}]))
    sys.exit(0)
record()
sys.exit(1)
'''


def fail(message):
    sys.exit(f'app-settings: FAIL: {message}')


def check(condition, message):
    if not condition:
        fail(message)


work = Path(tempfile.mkdtemp(prefix='app-settings.'))
home, shims = work / 'home', work / 'bin'
state_file, shim_log, run_out = work / 'shim-state.json', work / 'shim.log', work / 'run.out'


def set_state(**state):
    state_file.write_text(json.dumps(state), encoding='utf-8')


def calls(tool):
    if not shim_log.exists():
        return []
    entries = [json.loads(line) for line in shim_log.read_text(encoding='utf-8').splitlines()]
    return [entry['argv'] for entry in entries if entry['tool'] == tool]


def settings(*argv, request=None):
    """(exit code, the JSON answer on the last stdout line, the whole stdout) of scripts/settings.py."""
    env = {'HOME': str(home), 'PATH': f'{shims}:/usr/bin:/bin', 'LANG': 'C.UTF-8', 'SHIM_STATE': str(state_file),
           'SHIM_LOG': str(shim_log), 'SHIM_RUN_OUT': str(run_out)}
    data = None if request is None else json.dumps(request).encode('utf-8')
    done = subprocess.run(['python3', '-I', str(REPO / 'scripts/settings.py'), *argv], input=data,
                          stdin=subprocess.DEVNULL if data is None else None, capture_output=True, env=env,
                          cwd=str(work), timeout=120)
    out = done.stdout.decode('utf-8')
    lines = out.splitlines()
    check(lines, f'{" ".join(argv)}: no output (stderr: {done.stderr.decode("utf-8", "replace")[-500:]})')
    return done.returncode, json.loads(lines[-1]), out


def env_lines(rel):
    path = home / rel
    check(stat.S_IMODE(path.stat().st_mode) == 0o600, f'~/{rel} is not mode 0600')
    return path.read_text(encoding='utf-8').splitlines()


def expect_lines(expected):
    for rel, wanted in expected.items():
        lines = env_lines(rel)
        for line in wanted:
            check(line in lines, f'~/{rel} lacks {line!r}')


def expect_background(answer, *, install, restart):
    check(answer.get('ok') is True and answer.get('started') is True, f'apply did not start: {answer}')
    check(answer['install'] is install and answer['restart'] == restart, f'unexpected plan: {answer}')
    runs = calls('systemd-run')
    check(runs, 'no systemd-run call')
    argv = runs[-1]
    expected = ['--user', '--quiet', '--collect', f'--unit={APP}-settings-apply.service',
                f'--property=RuntimeMaxSec={MANIFEST.get("apply_timeout", 1800)}',
                f'--description=Apply {APP} settings ({answer["id"]})', '--']
    check(argv[:len(expected)] == expected, f'systemd-run argv: {argv}')
    tail = argv[len(expected):]
    check(tail[1:] == ['-I', str(REPO / 'scripts/lib/woow_app_settings.py'), 'run'], f'background command: {tail}')


try:
    shims.mkdir(parents=True)
    (shims / 'shim').write_text(SHIM, encoding='utf-8')
    (shims / 'shim').chmod(0o755)
    for tool in ('systemctl', 'systemd-run', 'podman', 'git'):
        (shims / tool).symlink_to('shim')
    env_path = home / ENV_REL
    env_path.parent.mkdir(parents=True)
    shutil.copyfile(ENV_EXAMPLE, env_path)
    env_path.chmod(0o600)
    for rel, text in EXTRA_FILES.items():
        (home / rel).parent.mkdir(parents=True, exist_ok=True)
        (home / rel).write_text(text, encoding='utf-8')
        (home / rel).chmod(0o600)
    quadlet = home / '.local/state/woow-quadlet' / QUADLET_APP
    quadlet.mkdir(parents=True)
    (quadlet / 'manifest').write_text('installed by tests/app-settings.sh\n', encoding='utf-8')
    set_state(systemd_run='record')

    # get on a fresh home: the manifest passes the engine's checks and every field reads its default.
    code, answer, _ = settings('get')
    check(code == 0 and answer.get('ok') is True, f'get failed: {answer}')
    check(answer['schema'] == 2 and answer['engine'] == '2.0.7' and answer['app'] == APP, f'get header: {answer}')
    check(answer['installed'] is True, 'get: not installed although the quadlet-lib manifest exists')
    check([field['key'] for field in answer['fields']] == FIELDS, f'fields: {[f["key"] for f in answer["fields"]]}')
    check([action['id'] for action in answer['actions']] == ACTIONS, f'actions: {answer["actions"]}')
    check('problems' not in answer, f'the example env file reads with problems: {answer.get("problems")}')
    check(set(answer['docs']) == {'guide', 'changelog', 'homepage'}, f'docs: {answer["docs"]}')
    check(answer['docs']['homepage'].startswith('https://github.com/WOOWTECH/'), f'homepage: {answer["docs"]}')
    check(answer['package_version'], 'get: no package_version')
    for field in answer['fields']:
        value = answer['values'][field['key']]
        if field['type'] == 'password':
            check(value == {'set': False}, f'{field["key"]}: a fresh secret reads {value}')
        elif field['type'] == 'env_list':
            check(value == [], f'{field["key"]}: {value}')
        elif 'default' in field:
            check(value == field['default'], f'{field["key"]}: example {value!r} differs from default {field["default"]!r}')
    print(f'app-settings: ok: get ({len(FIELDS)} fields, {len(ACTIONS)} actions, version {answer["package_version"]})')

    # Refusals: exit 1, one JSON line, nothing stored, nothing started.
    before = env_path.read_bytes()
    for request, code_wanted in (({'set': {'no_such_field': 'x'}}, 'unknown-field'),
                                 ({'set': {BAD_VALUE[0]: BAD_VALUE[1]}, 'confirm': [BAD_VALUE[0]]}, BAD_VALUE[2]),
                                 ({'set': {}, 'extra': 1}, 'input')):
        code, answer, _ = settings('apply', request=request)
        check(code == 1 and answer.get('code') == code_wanted, f'{request}: {answer}')
    check(env_path.read_bytes() == before and not calls('systemd-run'), 'a refused apply changed something')
    print('app-settings: ok: refusals')

    if INSTALL_CHANGE:
        wanted, confirm, lines = INSTALL_CHANGE
        names = [name for field in MANIFEST['fields'] if field['key'] in wanted
                 for name in ([field['env']] if isinstance(field.get('env'), str) else field.get('env', []))]
        kept = [line for line in env_path.read_text(encoding='utf-8').splitlines()
                if not any(line.startswith(f'{name}=') for name in names)]
        code, answer, _ = settings('apply', request={'set': wanted, 'confirm': confirm})
        check(code == 0, f'install apply: {answer}')
        expect_background(answer, install=True, restart=[])
        expect_lines(lines)
        check(all(line in env_lines(ENV_REL) for line in kept), 'apply lost a line of the env file')
        status = json.loads((home / '.local/state' / APP / 'settings-apply.json').read_text(encoding='utf-8'))
        check(status['state'] == 'queued' and status['changes'] == list(wanted), f'status: {status}')
        print(f'app-settings: ok: install apply of {", ".join(wanted)}')

    for wanted, confirm, lines in RUNTIME_CHANGES:
        units = MANIFEST['units']
        set_state(systemd_run='exec', loaded=units, running=units)
        before_calls = len(calls('systemctl'))
        code, answer, _ = settings('apply', request={'set': wanted, 'confirm': confirm})
        check(code == 0, f'runtime apply: {answer}')
        restart = sorted({unit for field in MANIFEST['fields'] if field['key'] in wanted
                          for unit in field.get('restart', [])}, key=units.index)
        expect_background(answer, install=False, restart=restart)
        expect_lines(lines)
        new_calls = calls('systemctl')[before_calls:]
        check(['--user', 'try-restart', *restart] in new_calls, f'try-restart: {new_calls}')
        check(not any(argv[1:2] in (['start'], ['restart']) for argv in calls('systemctl')), 'systemctl start/restart')
        status = json.loads((home / '.local/state' / APP / 'settings-apply.json').read_text(encoding='utf-8'))
        check(status['state'] == 'succeeded', f'background run: {status} {run_out.read_text(encoding="utf-8")}')
        print(f'app-settings: ok: runtime apply of {", ".join(wanted)} (try-restart {" ".join(restart)})')
        set_state(systemd_run='record')

    if RESERVED_ENV:
        env_list = next(field['key'] for field in MANIFEST['fields'] if field['type'] == 'env_list')
        code, answer, _ = settings('apply', request={'set': {env_list: [{'name': RESERVED_ENV, 'value': 'x'}]}})
        check(code == 1 and answer['code'] == 'env-reserved', f'{RESERVED_ENV} in {env_list}: {answer}')
        print(f'app-settings: ok: {env_list} refuses {RESERVED_ENV}')

    if SECRET_FIELD:
        secret = 'sk-test-' + os.urandom(12).hex()
        field = next(field for field in MANIFEST['fields'] if field['key'] == SECRET_FIELD)
        code, answer, out = settings('apply', request={'set': {SECRET_FIELD: secret}, 'confirm': []})
        check(code == 0 and answer.get('ok') is True, f'secret apply: {answer}')
        check(f'{field["env"] if isinstance(field["env"], str) else field["env"][0]}={secret}' in env_lines(
            field.get('storage', {}).get('file', ENV_REL)), 'the secret is not in the env file')
        code, answer, get_out = settings('get')
        check(answer['values'][SECRET_FIELD] == {'set': True}, f'{SECRET_FIELD} after apply: {answer["values"]}')
        leaks = [out, get_out, shim_log.read_text(encoding='utf-8')]
        leaks += [path.read_text(encoding='utf-8', errors='replace')
                  for path in (home / '.local/state' / APP).iterdir() if path.is_file()]
        check(not any(secret in text for text in leaks), 'a secret leaked into stdout, argv or the state files')
        print(f'app-settings: ok: {SECRET_FIELD} is stored 0600 and never printed')

    if ACTION:
        code, answer, _ = settings('action', ACTION, request={})
        action = next(entry for entry in MANIFEST['actions'] if entry['id'] == ACTION)
        if 'confirm' in action:
            check(code == 1 and answer['code'] == 'confirm-required', f'action without confirm: {answer}')
            code, answer, _ = settings('action', ACTION, request={'confirm': True})
        check(code == 0 and answer.get('started') is True and answer['action'] == ACTION, f'action: {answer}')
        argv = calls('systemd-run')[-1]
        check(argv[3] == f'--unit={APP}-settings-apply.service' and argv[-1] == 'run', f'action argv: {argv}')
        print(f'app-settings: ok: action {ACTION}')

    for name in ('guide', 'changelog'):
        code, answer, _ = settings('doc', name)
        check(code == 0 and answer['ok'] and answer['markdown'].strip(), f'doc {name}: {answer.get("error")}')
    print('app-settings: ok: doc guide and changelog')

    # ---- Hermes ---------------------------------------------------------------------------------------------
    # The provider keys can be cleared (0.23.6-quadlet.2): the engine removes the hermes.env line, and on the next
    # start 03-woow-dotenv removes the copy it wrote in /opt/data/.env (tests/test-dotenv-clear.py).
    for field in MANIFEST['fields']:
        if field['type'] == 'password':
            check(field.get('clearable') is True, f'{field["key"]} is not clearable')
            value = 'sk-test-' + os.urandom(12).hex()
            code, answer, out = settings('apply', request={'set': {field['key']: value}, 'confirm': []})
            check(code == 0 and answer.get('ok') is True, f'set {field["key"]}: {answer}')
            code, answer, out2 = settings('apply', request={'clear': [field['key']]})
            check(code == 0 and answer.get('ok') is True, f'clear {field["key"]}: {answer}')
            check(not any(line.startswith(field['env'] + '=') for line in env_lines(ENV_REL)),
                  f'{field["env"]} is still in hermes.env after clear')
            code, answer, get_out = settings('get')
            check(answer['values'][field['key']] == {'set': False}, f'{field["key"]} after clear: {answer["values"]}')
            check(value not in out + out2 + get_out, f'{field["key"]} leaked into stdout')
            code, answer, _ = settings('apply', request={'clear': [field['key']]})
            check(code == 1 and answer['code'] == 'no-change', f'second clear {field["key"]}: {answer}')
    print('app-settings: ok: the provider keys and the GitHub token can be cleared; hermes.env loses the line')

    # The public URL needs its confirmation and always writes both keys, which install.sh requires to be equal.
    code, answer, _ = settings('apply', request={'set': {'public_url': 'https://other.example.com'}})
    check(code == 1 and answer['code'] == 'confirm-required', f'public_url without confirm: {answer}')
    code, answer, _ = settings('get')
    check(answer['values']['public_url'] == 'https://hermes.example.com' and 'problems' not in answer,
          f'public_url after apply: {answer["values"]["public_url"]} {answer.get("problems")}')
    print('app-settings: ok: public_url needs its confirmation; both URL keys stay equal')

    # env_vars: the second env file of the unit, read after hermes.env; hermes.env is never touched by it.
    unit = (REPO / 'quadlet/hermes-agent.container').read_text(encoding='utf-8')
    env_files = re.findall(r'^EnvironmentFile=(.*)$', unit, re.M)
    check(env_files == ['%h/' + ENV_REL, '%h/' + EXTRA_REL], f'EnvironmentFile= lines: {env_files}')
    field = next(field for field in MANIFEST['fields'] if field['key'] == 'env_vars')
    check(field['storage'] == {'kind': 'env_block', 'file': EXTRA_REL}, f'env_vars storage: {field["storage"]}')
    before = env_path.read_bytes()
    code, answer, _ = settings('apply', request={'set': {'env_vars': [
        {'name': 'MCP_EXAMPLE_ENDPOINT', 'value': 'https://mcp.example.com/sse'}, {'name': 'TZ', 'value': 'Asia/Taipei'}]}})
    check(code == 0 and answer['changes'] == ['env_vars'], f'env_vars apply: {answer}')
    check(env_path.read_bytes() == before, 'an env_vars apply changed hermes.env')
    extra = env_lines(EXTRA_REL)
    check(extra[0] == '# created by install.sh (hermes_settings_files)', 'the extra file lost its header')
    check(extra[-1] == '# END woow-app-settings env_vars' and 'TZ=Asia/Taipei' in extra, f'extra file: {extra}')
    print('app-settings: ok: env_vars lives in hermes-extra.env, the unit\'s second EnvironmentFile=')

    # Every name the unit, the image or the package sets is refused by env_vars (in-process: the same checks).
    spec = importlib.util.spec_from_file_location('engine', REPO / 'scripts/lib/woow_app_settings.py')
    engine = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(engine)
    manifest = engine.validate_manifest(MANIFEST)
    env_vars = next(field for field in manifest['fields'] if field['key'] == 'env_vars')
    names = set(re.findall(r'^Environment=([A-Za-z_][A-Za-z0-9_]*)=', unit, re.M))
    names |= set(re.findall(r'^Secret=[^,\n]+,.*target=([A-Za-z_][A-Za-z0-9_]*)', unit, re.M))
    containerfile = (REPO / 'container/Containerfile').read_text(encoding='utf-8')
    for block in re.findall(r'^ENV ((?:.*\\\n)*.*)$', containerfile, re.M):
        names |= set(re.findall(r'(?:^|\s)([A-Za-z_][A-Za-z0-9_]*)=', block))
    names |= set(re.findall(r'^([A-Za-z_][A-Za-z0-9_]*)=', ENV_EXAMPLE.read_text(encoding='utf-8'), re.M))
    names |= {'HERMES_PASEO_INGRESS_ORIGIN', 'HERMES_HOME', 'PATH', 'HOME', 'PYTHONPATH', 'LD_PRELOAD'}
    check(len(names) > 30 and {'API_SERVER_KEY', 'HERMES_UID', 'NODE_OPTIONS', 'WOOW_HERMES_BIND'} <= names,
          f'the name scan found too little: {sorted(names)}')
    for name in sorted(names):
        try:
            engine.normalize_env_list(env_vars, [{'name': name, 'value': 'x'}], manifest['reserved'], frozenset())
        except engine.Refusal as refusal:
            check(refusal.code == 'env-reserved', f'{name}: {refusal.code}')
        else:
            fail(f'env_vars accepts {name}, which the unit, the image or the package sets')
    for name in ('MCP_BROWSERLESS_MCP_API_KEY', 'TZ', 'HTTPS_PROXY'):
        engine.normalize_env_list(env_vars, [{'name': name, 'value': 'x'}], manifest['reserved'], frozenset())
    print(f'app-settings: ok: env_vars refuses all {len(names)} names the unit, the image and the package set')
    # Engine 2.0.5: another spelling of such a name (other case, extra "__" around it) is refused as the same setting.
    others = sorted({spelling for name in names for spelling in (name.lower(), f'__{name}__')} - names)
    for name in others:
        try:
            engine.normalize_env_list(env_vars, [{'name': name, 'value': 'x'}], manifest['reserved'], frozenset())
        except engine.Refusal as refusal:
            check(refusal.code == 'env-reserved', f'{name}: {refusal.code}')
        else:
            fail(f'env_vars accepts {name}, another spelling of a name the unit, the image or the package sets')
    print(f'app-settings: ok: env_vars also refuses {len(others)} other spellings of them (case, extra "__")')
finally:
    shutil.rmtree(work, ignore_errors=True)
print('app-settings: all checks passed')
PY

# ---- install.sh's part: hermes_settings_files (scripts/hermes-helpers.sh) ------------------------------------------
# package-dir names this checkout (0600) and the extra env file exists (0600) after every real run, an existing extra
# file keeps its content, a symlink is refused and --dry-run writes nothing. install.sh runs it before it stops for the
# first review, so the settings page can be used to fill the settings in.
fake=$(mktemp -d "${TMPDIR:-/tmp}/app-settings-home.XXXXXX")
trap 'rm -rf "$fake"' EXIT
helpers() { # helpers [--dry-run]: hermes_settings_files with HOME=$fake in a subshell
  (
    export HOME=$fake
    if [[ ${1-} == --dry-run ]]; then export QL_DRY_RUN=1; fi
    # shellcheck source=../scripts/lib/quadlet-lib.sh
    . "$REPO/scripts/lib/quadlet-lib.sh"
    # shellcheck source=../scripts/common.sh
    . "$REPO/scripts/common.sh"
    # shellcheck source=../scripts/hermes-helpers.sh
    . "$REPO/scripts/hermes-helpers.sh"
    hermes_settings_files
    hermes_publish_package_dir
  )
}
fail_sh() { printf 'app-settings: FAIL: %s\n' "$*" >&2; exit 1; }
cfg=$fake/.config/hermes
helpers --dry-run
[[ ! -e $cfg ]] || fail_sh "--dry-run wrote $cfg"
helpers
[[ $(<"$cfg/package-dir") == "$REPO" && $(stat -c %a "$cfg/package-dir") == 600 ]] || fail_sh 'package-dir'
[[ $(stat -c %a "$cfg/hermes-extra.env") == 600 ]] || fail_sh 'hermes-extra.env is not 0600'
printf 'MCP_EXAMPLE_ENDPOINT=https://mcp.example.com/sse\n' >"$cfg/hermes-extra.env"
chmod 644 "$cfg/hermes-extra.env"
helpers
[[ $(<"$cfg/hermes-extra.env") == 'MCP_EXAMPLE_ENDPOINT=https://mcp.example.com/sse' ]] || fail_sh 'an existing extra file was rewritten'
[[ $(stat -c %a "$cfg/hermes-extra.env") == 600 ]] || fail_sh 'an existing extra file was not set back to 0600'
rm "$cfg/hermes-extra.env" && ln -s /dev/null "$cfg/hermes-extra.env"
if helpers 2>/dev/null; then fail_sh 'a symlinked extra file was accepted'; fi
ensure=$(grep -n '^ql_env_ensure ' scripts/install.sh | cut -d: -f1)
files=$(grep -nx 'hermes_settings_files' scripts/install.sh | cut -d: -f1)
review=$(grep -n '^if \[\[ .QL_ENV_CREATED == 1 ' scripts/install.sh | cut -d: -f1)
if [[ -z $ensure || -z $files || -z $review ]] || ((ensure > files || files > review)); then
  fail_sh 'install.sh must run hermes_settings_files after ql_env_ensure and before the first-run review stop'
fi
echo 'app-settings: ok: install.sh writes package-dir and creates hermes-extra.env (0600), dry-run writes nothing'
