import requests
import json
from flask import Flask, Response, redirect
import yaml
import get
import config
import utils
import globals as globals

import webui.uiMain as webui
# Create a Flask application
app = Flask(__name__)


def buildYML(routers, tcp_routers=None, udp_routers=None):
    from urllib.parse import urlparse

    def node_address_for_tcp_udp():
        """TCP/UDP services need an 'address' (host:port), not a 'url'."""
        parsed = urlparse(config.NODE_ADDRESS if '://' in config.NODE_ADDRESS
                          else '//' + config.NODE_ADDRESS)
        host = parsed.hostname or config.NODE_ADDRESS
        port = parsed.port
        if port is None:
            port = 443 if parsed.scheme == 'https' else 80
        return f"{host}:{port}"

    def relay_service(name, address=None):
        server_key = 'address' if address else 'url'
        return {
            name: {
                "loadBalancer": {
                    "servers": [
                        {
                            server_key: address or config.NODE_ADDRESS
                        }
                    ]
                }
            }
        }

    services = relay_service(config.NODE_NAME+"-relay")

    data = {
        'http': {
            'routers': routers,
            'services': services
        },
    }

    # TCP routers must reference services defined in the 'tcp' section;
    # TCP/UDP service servers use 'address' (host:port) instead of 'url'
    tcp_udp_address = node_address_for_tcp_udp()
    if tcp_routers:
        data['tcp'] = {
            'routers': tcp_routers,
            'services': relay_service(config.NODE_NAME+"-relay-tcp", tcp_udp_address)
        }

    # UDP routers must reference services defined in the 'udp' section
    if udp_routers:
        data['udp'] = {
            'routers': udp_routers,
            'services': relay_service(config.NODE_NAME+"-relay-udp", tcp_udp_address)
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
