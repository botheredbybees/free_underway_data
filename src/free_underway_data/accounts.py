import os


CMEMS_ENV_PREFIXES = ('COPERNICUSMARINE_', 'EARTHDATA_', 'INFLUX_TOKEN')


def load_env_file(path, prefixes=CMEMS_ENV_PREFIXES):
    """Put the account lines of a .env file into the environment (values are never printed). Existing variables win."""
    try:
        with open(path) as f:
            lines = f.read().splitlines()
    except OSError:
        return 0
    n = 0
    for line in lines:
        line = line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, value = line.split('=', 1)
        key = key.strip()
        if not key.startswith(prefixes) or key in os.environ:
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in '\'"':
            value = value[1:-1]
        os.environ[key] = value
        n += 1
    return n

