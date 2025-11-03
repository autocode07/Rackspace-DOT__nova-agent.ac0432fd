
from __future__ import print_function
from __future__ import absolute_import


import logging
import os
import re


from subprocess import Popen
from subprocess import PIPE


from novaagent import utils
from novaagent.libs import DefaultOS


log = logging.getLogger(__name__)


class ServerOS(DefaultOS):
    def __init__(self):
        self.netconfig_dir = '/etc/sysconfig/network-scripts'
        self.interface_file_prefix = 'ifcfg'
        self.route_file_prefix = 'route'
        self.hostname_file = '/etc/hostname'
        self.network_file = '/etc/sysconfig/network'

    def _setup_interface(self, ifname, iface):
        interface_file = '{0}/{1}-{2}'.format(
            self.netconfig_dir,
            self.interface_file_prefix,
            ifname
        )
        # Check and see if there are extra arguments in ifcfg file
        extra_args = self._check_for_extra_settings(interface_file)

        # Backup the interface file
        utils.backup_file(interface_file)

        with open(interface_file, 'w') as iffile:
            iffile.write('# Automatically generated, do not edit\n\n')
            iffile.write('# Label {0}\n'.format(iface['label']))
            iffile.write('BOOTPROTO=static\n')
            iffile.write('DEVICE={0}\n'.format(ifname))
            for count, ip_info in enumerate(iface['ips']):
                if count == 0:
                    iffile.write('IPADDR={0}\n'.format(ip_info['ip']))
                    iffile.write('NETMASK={0}\n'.format(ip_info['netmask']))
                else:
                    iffile.write(
                        'IPADDR{0}={1}\n'.format(
                            count,
                            ip_info['ip']
                        )
                    )
                    iffile.write(
                        'NETMASK{0}={1}\n'.format(
                            count,
                            ip_info['netmask']
                        )
                    )

            if iface.get('gateway'):
                iffile.write('GATEWAY={0}\n'.format(iface['gateway']))

            if iface.get('ip6s'):
                iffile.write('IPV6INIT=yes\n')
                for count, ip6_info in enumerate(iface['ip6s']):
                    if count == 0:
                        iffile.write(
                            'IPV6ADDR={0}/{1}\n'.format(
                                ip6_info['ip'],
                                ip6_info['netmask']
                            )
                        )
                    else:
                        iffile.write(
                            'IPV6ADDR{0}={1}/{2}\n'.format(
                                count,
                                ip6_info['ip'],
                                ip6_info['netmask']
                            )
                        )

                iffile.write(
                    'IPV6_DEFAULTGW={0}%{1}\n'.format(
                        iface['gateway_v6'],
                        ifname
                    )
                )

            if iface.get('dns'):
                for count, dns in enumerate(iface['dns']):
                    iffile.write('DNS{0}={1}\n'.format(count + 1, dns))

            iffile.write('ONBOOT=yes\n')
            iffile.write('NM_CONTROLLED=no\n')

            if len(extra_args) > 0:
                for argument in extra_args:
                    iffile.write('{0}\n'.format(argument))

    def _check_for_extra_settings(self, interface_file):
        add_args = []

        # The below setting are set in _setup_interface and also ignoring lines
        # that start with # (comments) and lines with spaces at the beginning
        known_settings = [
            '^BOOTPROTO=', '^DEVICE=', '^GATEWAY=', '^IPV6INIT=', '^IPV6ADDR=',
            '^IPV6_DEFAULTGW=', '^ONBOOT=', '^NM_CONTROLLED=', '^DNS\d+?=',
            '^IPADDR\d+?=', '^NETMASK\d+?=', '^#', '^\s+'
        ]
        log.debug('Checking for additional arguments for ifcfg')
        pattern = re.compile('|'.join(known_settings))
        with open(interface_file, 'r') as file:
            for line in file:
                if not pattern.search(line):
                    add_args.append(line.strip())

        log.debug(
            'Found {0} extra arguments to '
            'add to ifcfg file'.format(len(add_args))
        )
        return add_args

    def _setup_routes(self, ifname, iface):
        route_file = '{0}/{1}-{2}'.format(
            self.netconfig_dir,
            self.route_file_prefix,
            ifname
        )
        utils.backup_file(route_file)
        with open(route_file, 'w') as routefile:
            for count, route in enumerate(iface['routes']):
                routefile.write(
                    'ADDRESS{0}={1}\n'.format(
                        count,
                        route['route']
                    )
                )
                routefile.write(
                    'NETMASK{0}={1}\n'.format(
                        count,
                        route['netmask']
                    )
                )
                routefile.write(
                    'GATEWAY{0}={1}\n'.format(
                        count,
                        route['gateway']
                    )
                )

    def _setup_hostname(self, client):
        hostname = utils.get_hostname(client)
        completed = False
        if os.path.exists('/usr/bin/hostnamectl'):
            utils.backup_file(self.hostname_file)
            p = Popen(
                ['hostnamectl', 'set-hostname', hostname],
                stdout=PIPE,
                stderr=PIPE,
                stdin=PIPE
            )
            out, err = p.communicate()
            if p.returncode != 0:
                log.error('Error using hostnamectl: {0}'.format(err))
            else:
                # Do not run hostname since it was successful
                completed = True

        if not completed:
            p = Popen(
                ['hostname', hostname],
                stdout=PIPE,
                stderr=PIPE,
                stdin=PIPE
            )
            out, err = p.communicate()
            if p.returncode != 0:
                log.error('Error using hostname: {0}'.format(err))

        return p.returncode, hostname

    def resetnetwork(self, name, value, client):
        """TODO: Implement this function"""
        if not value:
            log.error('No network configuration provided')
            return 1
    
        try:
            # Set up hostname first
            returncode, hostname = self._setup_hostname(client)
            if returncode != 0:
                log.error('Failed to set hostname')
                return returncode
        
            # Process each network interface
            for interface_name, interface_config in value.items():
                log.info('Setting up interface: {0}'.format(interface_name))
            
                # Set up the interface configuration
                self._setup_interface(interface_name, interface_config)
            
                # Set up routes if they exist
                if interface_config.get('routes'):
                    self._setup_routes(interface_name, interface_config)
        
            log.info('Network reset completed successfully')
            return 0
        
        except Exception as e:
            log.error('Error resetting network: {0}'.format(str(e)))
            return 1
