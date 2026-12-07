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


def tcp_udp_services(entrypoints, protocol):
    """
    Build a services dict for TCP/UDP routers, one service per entrypoint,
    since each entrypoint has its own specific port on the node.
    Returns (services, router_service_map) where router_service_map maps
    an entrypoint name to the service name routers should reference.
    """
    entrypoint_details = get.get_entrypoint_details()
    host = node_host()

    services = {}
    service_map = {}
    for entrypoint in entrypoints:
        port = utils.entryPointPort(entrypoint, entrypoint_details)
        if port is None:
            from globals import logger
            logger.warning(
                f"Could not determine port for entry point '{entrypoint}'. "
                f"Skipping {protocol} service for it.")
            continue
        service_name = f"{config.NODE_NAME}-relay-{protocol}-{entrypoint}"
        services[service_name] = {
            "loadBalancer": {
                "servers": [
                    {
                        "address": f"{host}:{port}"
                    }
                ]
            }
        }
        service_map[entrypoint] = service_name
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

    # TCP/UDP routers get one service per entrypoint, since each
    # entrypoint has its own specific port on the node
    if tcp_routers:
        tcp_services, tcp_service_map = tcp_udp_services(
            {ep for r in tcp_routers.values() for ep in r['entryPoints']},
            'tcp')
        for router in tcp_routers.values():
            router['service'] = tcp_service_map.get(
                router['entryPoints'][0],
                config.NODE_NAME+"-relay-tcp")
        if tcp_services:
            data['tcp'] = {
                'routers': tcp_routers,
                'services': tcp_services
            }

    if udp_routers:
        udp_services, udp_service_map = tcp_udp_services(
            {ep for r in udp_routers.values() for ep in r['entryPoints']},
            'udp')
        for router in udp_routers.values():
            router['service'] = udp_service_map.get(
                router['entryPoints'][0],
                config.NODE_NAME+"-relay-udp")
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
            entrypoints, deny = utils.entryPointsTranslation(
                router_info.get('entryPoints', []))
            if deny or not globals.router_matcher(router_name):
                continue
            entry = {
                "service": config.NODE_NAME+"-relay-tcp",
                "entryPoints": entrypoints,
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
            entrypoints, deny = utils.entryPointsTranslation(
                router_info.get('entryPoints', []))
            if deny or not globals.router_matcher(router_name):
                continue
            udp_routers[router_name] = {
                "service": config.NODE_NAME+"-relay-udp",
                "entryPoints": entrypoints,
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
