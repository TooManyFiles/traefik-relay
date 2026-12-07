import requests
import json
from urllib.parse import urlparse
from flask import Flask, Response, redirect
import yaml
import get
import config
import utils
import globals as globals

import webui.uiMain as webui
# Create a Flask application
app = Flask(__name__)


def node_host():
    """Extract the hostname from NODE_ADDRESS."""
    parsed = urlparse(config.NODE_ADDRESS if '://' in config.NODE_ADDRESS
                      else '//' + config.NODE_ADDRESS)
    return parsed.hostname or config.NODE_ADDRESS


def tcp_udp_services(pairs, protocol):
    """
    Build a services dict for TCP/UDP routers, one service per local
    entrypoint, since each entrypoint has its own specific port on the node.

    pairs is an iterable of (local_entrypoint, remote_entrypoint) tuples.
    Returns (services, service_map) where service_map maps a local
    entrypoint name to the service name routers should reference.
    Falls back to the default port derived from NODE_ADDRESS when the
    entrypoint's port cannot be determined, so routers are never dropped.
    """
    entrypoint_details = get.get_entrypoint_details()
    host = node_host()
    scheme = urlparse(config.NODE_ADDRESS).scheme
    default_port = 443 if scheme == 'https' else 80

    services = {}
    service_map = {}
    for local, remote in pairs:
        if local in service_map:
            continue
        port = utils.entryPointPort(local, entrypoint_details)
        if port is None:
            globals.logger.warning(
                f"Could not determine port for entry point '{local}' "
                f"(local Traefik has {len(entrypoint_details)} entrypoints). "
                f"Falling back to default port {default_port} for "
                f"{protocol} service.")
            port = default_port
        service_name = f"{config.NODE_NAME}-relay-{protocol}-{local}"
        services[service_name] = {
            "loadBalancer": {
                "servers": [
                    {
                        "address": f"{host}:{port}"
                    }
                ]
            }
        }
        service_map[local] = service_name
    return services, service_map


def buildYML(routers, tcp_routers=None, udp_routers=None):
    services = {
        config.NODE_NAME+"-relay": {
            "loadBalancer": {
                "servers": [
                    {
                        "url": config.NODE_ADDRESS
                    }
                ]
            }
        }
    }

    data = {
        'http': {
            'routers': routers,
            'services': services
        },
    }

    # TCP/UDP routers get one service per local entrypoint, since each
    # entrypoint has its own specific port on the node. The routers
    # reference the services selected by their (local) entrypoint.
    if tcp_routers:
        pairs = {pair for r in tcp_routers.values() for pair in r['entrypointPairs']}
        tcp_services, tcp_service_map = tcp_udp_services(pairs, 'tcp')
        for router in tcp_routers.values():
            pairs = router['entrypointPairs']
            local_ep = pairs[0][0]
            router['service'] = tcp_service_map.get(
                local_ep, config.NODE_NAME+"-relay-tcp")
            router['entryPoints'] = [remote for _, remote in pairs]
            del router['entrypointPairs']
        if tcp_services:
            data['tcp'] = {
                'routers': tcp_routers,
                'services': tcp_services
            }

    if udp_routers:
        pairs = {pair for r in udp_routers.values() for pair in r['entrypointPairs']}
        udp_services, udp_service_map = tcp_udp_services(pairs, 'udp')
        for router in udp_routers.values():
            pairs = router['entrypointPairs']
            local_ep = pairs[0][0]
            router['service'] = udp_service_map.get(
                local_ep, config.NODE_NAME+"-relay-udp")
            router['entryPoints'] = [remote for _, remote in pairs]
            del router['entrypointPairs']
        if udp_services:
            data['udp'] = {
                'routers': udp_routers,
                'services': udp_services
            }

    yaml_content = yaml.dump(data, default_flow_style=False)
    return yaml_content

# Route to serve YAML content


@app.route('/traefik/dynamic.yml', methods=['GET'])
def serve_yaml():
    routers = {}
    tcp_routers = {}
    udp_routers = {}
    data = get.get_http_routers()
    for router_name, router_info in data.items():
        router_name, router_src = router_name.split('@')
        if router_src == "docker":
            entrypoints, deny = utils.entryPointsTranslation(
                router_info.get('entryPoints', []))
            if deny or not globals.router_matcher(router_name):
                continue
            data = {
                "rule": router_info.get('rule', ''),
                "service": config.NODE_NAME+"-relay",
                "entryPoints": entrypoints,
            }
            routers[router_name] = data

    data = get.get_tcp_routers()
    for router_name, router_info in data.items():
        router_name, router_src = router_name.split('@')
        if router_src == "docker":
            pairs, deny = utils.entryPointsMapping(
                router_info.get('entryPoints', []))
            if deny or not pairs or not globals.router_matcher(router_name):
                continue
            entry = {
                "service": config.NODE_NAME+"-relay-tcp",
                "entrypointPairs": pairs,
            }
            # TCP routers use a HostSNI rule (may be empty, e.g. for
            # catch-all routers)
            rule = router_info.get('rule', '')
            if rule:
                entry["rule"] = rule
            tcp_routers[router_name] = entry

    data = get.get_udp_routers()
    for router_name, router_info in data.items():
        router_name, router_src = router_name.split('@')
        if router_src == "docker":
            pairs, deny = utils.entryPointsMapping(
                router_info.get('entryPoints', []))
            if deny or not pairs or not globals.router_matcher(router_name):
                continue
            udp_routers[router_name] = {
                "service": config.NODE_NAME+"-relay-udp",
                "entrypointPairs": pairs,
            }

    # Return YAML content as a response with 'application/x-yaml' MIME type
    return Response(buildYML(routers, tcp_routers, udp_routers),
                    mimetype='application/x-yaml')


def shouldRelay(router_name):
    return globals.router_matcher(router_name)
# Redirect from / to /webui


@app.route('/')
def redirect_to_webui():
    return redirect('/webui', code=302)


# Run the Flask application
if __name__ == '__main__':
    webui.register_blueprint(app)
    app.run(debug=True, host='0.0.0.0', port=5000)
