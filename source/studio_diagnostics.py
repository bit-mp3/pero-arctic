"""Read-only local measurements and writing styles for both source and frozen CLI."""
import json
from pathlib import Path
import tempfile


def add_arguments(p):
    group = p.add_argument_group('Offline comparisons, calibration and writing styles')
    actions = group.add_mutually_exclusive_group()
    actions.add_argument('--capture-diff', nargs=2, metavar=('REFERENCE', 'ACTUAL'),
                         help='Compare two local GRBL captures or G-code files')
    group.add_argument('--tolerance', type=float, metavar='MM', help='Path comparison tolerance in mm')
    actions.add_argument('--calibrate', metavar='MEASUREMENTS.json', help='Estimate scale and pitch without moving any axis')
    actions.add_argument('--style-template', metavar='OUT.toml', help='Create a new editable writing preset')
    actions.add_argument('--import-style', metavar='STYLE', help='Convert TOML or INI into a JSON preset file')
    group.add_argument('--preset-file', metavar='OUT.json', help='New subject presets file for --import-style')


def validate(args, argv, cli):
    modes = ('capture_diff', 'calibrate', 'style_template', 'import_style')
    args.offline_action = next((name for name in modes if getattr(args, name) is not None), None)
    if not args.offline_action:
        if args.preset_file is not None or args.tolerance is not None:
            raise ValueError('Specify --import-style with --preset-file, or --capture-diff with --tolerance.')
        return
    mode = args.offline_action
    allowed = {'--' + mode.replace('_','-'), '--report', '--out', '-o'}
    if mode == 'capture_diff':
        allowed.update(('--tolerance', '--gcode-z-up', '--gcode-z-down'))
        if args.tolerance is not None and not 0 <= args.tolerance <= 100:
            raise ValueError('Invalid comparison tolerance.')
    if mode == 'import_style':
        allowed.add('--preset-file')
        if not args.preset_file:
            raise ValueError('Use --preset-file NAME.json to save the writing preset.')
    seen = set()
    for arg in argv:
        if arg.startswith('--') or arg in ('-h', '-f', '-o'):
            key = arg.split('=', 1)[0]
            if key in seen or key not in allowed:
                raise ValueError('Use a single offline command with an explicit destination.')
            seen.add(key)
    if args.inputs or args.help or args.overwrite or args.prepare_send or args.send_plan:
        raise ValueError('Use the offline tool separately.')
    if mode == 'capture_diff':
        sources = args.capture_diff
    elif mode == 'style_template':
        sources = []
    else:
        sources = [getattr(args, mode)]
    args.offline_sources = [cli.local(path) for path in sources]
    args.offline_target = None
    if mode in ('style_template', 'import_style'):
        target = cli.local(args.style_template if mode == 'style_template' else args.preset_file)
        extension = '.toml' if mode == 'style_template' else '.json'
        if target.suffix.lower()!=extension or target.is_symlink() or target.exists():
            raise ValueError('Choose a new ' + extension + ' output file.')
        args.offline_target = target


def run(args, dest, cli):
    mode = args.offline_action
    paths = args.offline_sources
    report = dict(success=True, operation=mode)
    if mode == 'capture_diff':
        from capture_metrics import compare
        report['comparison'] = compare(*(cli.read_bytes(p, 32*1024*1024) for p in paths),
                                       up=args.gcode_z_up, down=args.gcode_z_down,
                                       tolerance=.1 if args.tolerance is None else args.tolerance)
    elif mode == 'calibrate':
        from capture_metrics import calibrate
        report['calibration'] = calibrate(cli.file_json(paths[0], 32*1024, unique=True))
    else:
        from style_interchange import dumps, loads, template
        target = args.offline_target
        if mode == 'style_template':
            payload = dumps(template())
        else:
            preset, warnings = loads(cli.read_bytes(paths[0], 256*1024), paths[0].suffix, lang='en')
            report['warnings'] = warnings
            payload = json.dumps({'version':1, 'subjects':[preset]}, ensure_ascii=False,
                                 allow_nan=False, indent=2).encode('utf-8')
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=target.parent) as temp:
            path = Path(temp)/'preset'
            path.write_bytes(payload)
            dest.publish(path, target)
        report['output'] = str(target)
    return 0, report
