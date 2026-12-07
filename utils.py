import re
from typing import Callable
import config
import globals
from globals import logger

def compile_router_matcher() -> Callable[[str], bool]:
    # Strip ^ and $ to re-wrap consistently
    def merge_patterns(patterns):
        stripped = [p.strip("^$") for p in patterns]
        return re.compile(r"^(" + "|".join(stripped) + r")$") if stripped else None

    allowed_regex = merge_patterns(config.allowed_router_names)
    excluded_regex = merge_patterns(config.allowed_router_names_exclude)

    def matcher(name: str) -> bool:
        if allowed_regex and not allowed_regex.match(name):
            return False
        if excluded_regex and excluded_regex.match(name):
            return False
        return True

    return matcher

globals.router_matcher = compile_router_matcher()


def entryPointPort(entryPoint, entrypoint_details):
    """
    Get the port of an entrypoint from entrypoint details as returned by
    the Traefik /api/entrypoints endpoint (dicts with 'name' and an
    'address' like ':2222' or ':2222/tcp').
    Returns None if the port cannot be determined.
    """
    ep = entrypoint_details.get(entryPoint)
    if not ep:
        return None
    port = ep.get('port')
    if port is None:
        address = ep.get('address', '')
        if ':' in address:
            # Strip protocol suffix, e.g. ':2222/tcp' -> '2222'
            port = address.rsplit(':', 1)[1].split('/', 1)[0]
    try:
        return int(port)
    except (TypeError, ValueError):
        return None


def entryPointsMapping(entryPoints):
    """
    Translate local entrypoint names to their configured remote names.
    Returns a list of (local_name, remote_name) tuples, or ([], True) if
    one of the entrypoints is mapped to -1 (deny).
    """
    output = []
    for entryPoint in entryPoints:
        if entryPoint in config.ENTRYPOINT_MAPPING:
            if config.ENTRYPOINT_MAPPING[entryPoint] == -1:
                return [], True
            pair = (entryPoint, config.ENTRYPOINT_MAPPING[entryPoint])
            if pair not in output:
                output.append(pair)
        else:
            logger.warning(f"Entry point '{entryPoint}' not found in mapping. Will not be left out.")
    return output, False


def entryPointsTranslation(entryPoints):
    output = []
    for local, remote in entryPointsMapping(entryPoints)[0]:
        if remote not in output:
            output.append(remote)
    return output, False