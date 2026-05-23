#!/usr/bin/env python3
"""
3x-ui CLI Client - Command-line interface for managing 3x-ui nodes

Usage:
    xui-cli.py <node_url> [options] <command> [args...]

Examples:
    # List all inbounds
    xui-cli.py http://node:2053 -u admin -p password inbounds list

    # Add client batch
    xui-cli.py http://node:2053 -u admin -p password clients batch-add 1 clients.json

    # Clone inbound
    xui-cli.py http://source:2053 -u admin -p pass1 clone 1 http://target:2053 admin pass2

    # Get server status
    xui-cli.py http://node:2053 -u admin -p password server status
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import argparse
import json
import uuid
from typing import Optional
from x_ui_client.client import XUIClient
from x_ui_client.exceptions import AuthenticationError, APIError, NotFoundError


class CLI:
    def __init__(self, client: XUIClient):
        self.client = client

    def print_json(self, data):
        """Pretty print JSON data"""
        print(json.dumps(data, indent=2, ensure_ascii=False))

    def print_table(self, headers, rows):
        """Print data as a simple table"""
        if not rows:
            print("(No data)")
            return

        # Calculate column widths
        widths = [len(h) for h in headers]
        for row in rows:
            for i, cell in enumerate(row):
                widths[i] = max(widths[i], len(str(cell)))

        # Print header
        header_line = " | ".join(h.ljust(w) for h, w in zip(headers, widths))
        print(header_line)
        print("-" * len(header_line))

        # Print rows
        for row in rows:
            print(" | ".join(str(cell).ljust(w) for cell, w in zip(row, widths)))

    # ========== Inbound Commands ==========

    def cmd_inbounds_list(self, args):
        """List all inbounds"""
        inbounds = self.client.get_inbounds()

        if args.json:
            self.print_json(inbounds)
            return

        rows = []
        for ib in inbounds:
            settings = json.loads(ib.get("settings", "{}"))
            num_clients = len(settings.get("clients", []))

            rows.append([
                ib['id'],
                ib.get('remark', 'N/A'),
                ib['protocol'],
                ib['port'],
                num_clients,
                "✓" if ib.get('enable') else "✗"
            ])

        self.print_table(
            ['ID', 'Remark', 'Protocol', 'Port', 'Clients', 'Enabled'],
            rows
        )
        print(f"\nTotal: {len(inbounds)} inbounds")

    def cmd_inbounds_get(self, args):
        """Get specific inbound details"""
        inbound = self.client.get_inbound(args.inbound_id)

        if args.json:
            self.print_json(inbound)
            return

        settings = json.loads(inbound.get("settings", "{}"))
        stream_settings = json.loads(inbound.get("streamSettings", "{}"))
        num_clients = len(settings.get("clients", []))

        print(f"Inbound ID: {inbound['id']}")
        print(f"Remark: {inbound.get('remark', 'N/A')}")
        print(f"Protocol: {inbound['protocol']}")
        print(f"Port: {inbound['port']}")
        print(f"Enabled: {'Yes' if inbound.get('enable') else 'No'}")
        print(f"Network: {stream_settings.get('network', 'N/A')}")
        print(f"Security: {stream_settings.get('security', 'N/A')}")
        print(f"Clients: {num_clients}")

        if args.show_clients:
            print(f"\nClients:")
            for i, client in enumerate(settings.get("clients", [])[:args.limit], 1):
                print(f"  {i}. {client.get('email', 'N/A')} ({client.get('id', 'N/A')[:8]}...)")

    def cmd_inbounds_delete(self, args):
        """Delete an inbound"""
        if not args.yes:
            confirm = input(f"Delete inbound {args.inbound_id}? [y/N]: ")
            if confirm.lower() != 'y':
                print("Cancelled")
                return

        success = self.client.delete_inbound(args.inbound_id)
        if success:
            print(f"✓ Inbound {args.inbound_id} deleted")
        else:
            print(f"✗ Failed to delete inbound {args.inbound_id}")
            sys.exit(1)

    # ========== Client Commands ==========

    def cmd_clients_list(self, args):
        """List clients in an inbound"""
        inbound = self.client.get_inbound(args.inbound_id)
        settings = json.loads(inbound.get("settings", "{}"))
        clients = settings.get("clients", [])

        if args.json:
            self.print_json(clients)
            return

        # Filter if search term provided
        if args.search:
            clients = [c for c in clients if args.search.lower() in c.get('email', '').lower()]

        # Limit results
        if args.limit:
            clients = clients[:args.limit]

        rows = []
        for client in clients:
            rows.append([
                client.get('email', 'N/A'),
                client.get('id', 'N/A')[:13] + "...",
                "✓" if client.get('enable') else "✗",
                client.get('totalGB', 0),
                client.get('expiryTime', 0)
            ])

        self.print_table(
            ['Email', 'UUID', 'Enabled', 'Total GB', 'Expiry'],
            rows
        )
        print(f"\nTotal: {len(clients)} clients")

    def cmd_clients_add(self, args):
        """Add a single client"""
        client_config = {
            "id": args.inbound_id,
            "settings": json.dumps({
                "clients": [{
                    "id": args.uuid or str(uuid.uuid4()),
                    "email": args.email,
                    "flow": "",
                    "limitIp": args.limit_ip or 0,
                    "totalGB": args.total_gb or 0,
                    "expiryTime": args.expiry or 0,
                    "enable": not args.disabled,
                    "tgId": "",
                    "subId": args.email
                }]
            })
        }

        success = self.client.add_client(client_config)
        if success:
            print(f"✓ Client '{args.email}' added to inbound {args.inbound_id}")
        else:
            print(f"✗ Failed to add client")
            sys.exit(1)

    def cmd_clients_batch_add(self, args):
        """Batch add clients from JSON file"""
        with open(args.clients_file, 'r') as f:
            clients = json.load(f)

        print(f"Adding {len(clients)} clients to inbound {args.inbound_id}...")

        success, count = self.client.batch_add_clients_to_inbound(
            args.inbound_id,
            clients,
            merge_with_existing=not args.replace
        )

        if success:
            print(f"✓ Successfully added {count} clients")
        else:
            print(f"✗ Failed to add clients")
            sys.exit(1)

    def cmd_clients_batch_sync(self, args):
        """Batch sync clients to all VLESS inbounds"""
        with open(args.clients_file, 'r') as f:
            clients = json.load(f)

        print(f"Syncing {len(clients)} clients to all VLESS inbounds...")

        results = self.client.batch_sync_clients_to_all_vless_inbounds(
            clients,
            email_suffix_template=args.email_suffix
        )

        total_success = 0
        total_failed = 0

        print("\nResults:")
        for inbound_id, (success, count) in results.items():
            status = "✓" if success else "✗"
            print(f"  Inbound {inbound_id}: {status} ({count} clients)")
            if success:
                total_success += count
            else:
                total_failed += count

        print(f"\nTotal: {total_success} succeeded, {total_failed} failed")

    def cmd_clients_delete(self, args):
        """Delete a client"""
        if not args.yes:
            confirm = input(f"Delete client '{args.email}' from inbound {args.inbound_id}? [y/N]: ")
            if confirm.lower() != 'y':
                print("Cancelled")
                return

        success = self.client.delete_client(args.inbound_id, args.email)
        if success:
            print(f"✓ Client '{args.email}' deleted")
        else:
            print(f"✗ Failed to delete client")
            sys.exit(1)

    # ========== Clone Commands ==========

    def cmd_clone_inbound(self, args):
        """Clone inbound to another node"""
        # Connect to target node
        target = XUIClient(args.target_url, args.target_user, args.target_pass, verify_ssl=False)
        target.login()

        print(f"Cloning inbound {args.inbound_id} to {args.target_url}...")

        new_inbound = self.client.clone_inbound_to_node(
            args.inbound_id,
            target,
            new_port=args.port,
            new_remark=args.remark
        )

        if new_inbound:
            settings = json.loads(new_inbound.get("settings", "{}"))
            num_clients = len(settings.get("clients", []))

            print(f"✓ Clone successful!")
            print(f"  New inbound ID: {new_inbound['id']}")
            print(f"  Port: {new_inbound['port']}")
            print(f"  Clients: {num_clients}")
        else:
            print(f"✗ Clone failed")
            sys.exit(1)

    def cmd_clone_export(self, args):
        """Export inbound configuration"""
        inbound = self.client.get_inbound(args.inbound_id)

        output_file = args.output or f"inbound_{args.inbound_id}_export.json"

        with open(output_file, 'w') as f:
            json.dump(inbound, f, indent=2, ensure_ascii=False)

        print(f"✓ Inbound {args.inbound_id} exported to {output_file}")

    def cmd_clone_import(self, args):
        """Import inbound configuration"""
        with open(args.input_file, 'r') as f:
            inbound_data = json.load(f)

        if args.port:
            inbound_data['port'] = args.port
        if args.remark:
            inbound_data['remark'] = args.remark

        print(f"Importing inbound from {args.input_file}...")

        new_inbound = self.client.import_inbound(inbound_data)

        if new_inbound:
            settings = json.loads(new_inbound.get("settings", "{}"))
            num_clients = len(settings.get("clients", []))

            print(f"✓ Import successful!")
            print(f"  New inbound ID: {new_inbound['id']}")
            print(f"  Port: {new_inbound['port']}")
            print(f"  Clients: {num_clients}")
        else:
            print(f"✗ Import failed")
            sys.exit(1)

    # ========== Server Commands ==========

    def cmd_server_status(self, args):
        """Get server status"""
        status = self.client.get_server_status()

        if args.json:
            self.print_json(status)
            return

        print(f"CPU Cores: {status.get('cpu', {}).get('cores', 'N/A')}")
        print(f"CPU Usage: {status.get('cpu', {}).get('usage', 'N/A')}%")
        print(f"Memory Total: {status.get('mem', {}).get('total', 0) / 1024 / 1024 / 1024:.2f} GB")
        print(f"Memory Used: {status.get('mem', {}).get('used', 0) / 1024 / 1024 / 1024:.2f} GB")
        print(f"Uptime: {status.get('uptime', 'N/A')}")

    def cmd_server_restart(self, args):
        """Restart Xray service"""
        if not args.yes:
            confirm = input("Restart Xray service? [y/N]: ")
            if confirm.lower() != 'y':
                print("Cancelled")
                return

        success = self.client.restart_xray_service()
        if success:
            print("✓ Xray service restarted")
        else:
            print("✗ Failed to restart Xray service")
            sys.exit(1)

    def cmd_server_online(self, args):
        """List online clients"""
        online = self.client.get_online_clients()

        if args.json:
            self.print_json(online)
            return

        if not online:
            print("No clients online")
            return

        for i, email in enumerate(online, 1):
            print(f"{i}. {email}")

        print(f"\nTotal: {len(online)} clients online")


def main():
    parser = argparse.ArgumentParser(
        description='3x-ui CLI Client - Manage 3x-ui nodes from command line',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # List all inbounds
  %(prog)s http://node:2053 -u admin -p password inbounds list

  # Get inbound details with clients
  %(prog)s http://node:2053 -u admin -p password inbounds get 1 --show-clients

  # Add single client
  %(prog)s http://node:2053 -u admin -p password clients add 1 user@example.com

  # Batch add clients from file
  %(prog)s http://node:2053 -u admin -p password clients batch-add 1 clients.json

  # Batch sync to all VLESS inbounds
  %(prog)s http://node:2053 -u admin -p password clients batch-sync clients.json

  # Clone inbound to another node
  %(prog)s http://source:2053 -u admin -p pass1 clone inbound 1 http://target:2053 admin pass2

  # Export inbound
  %(prog)s http://node:2053 -u admin -p password clone export 1 -o backup.json

  # Import inbound
  %(prog)s http://node:2053 -u admin -p password clone import backup.json

  # Server status
  %(prog)s http://node:2053 -u admin -p password server status

  # List online clients
  %(prog)s http://node:2053 -u admin -p password server online
        """
    )

    # Global arguments
    parser.add_argument('url', help='3x-ui panel URL (e.g., http://node:2053)')
    parser.add_argument('-u', '--username', default='admin', help='Admin username (default: admin)')
    parser.add_argument('-p', '--password', required=True, help='Admin password')
    parser.add_argument('--no-verify-ssl', action='store_true', help='Disable SSL verification')
    parser.add_argument('--json', action='store_true', help='Output in JSON format')

    subparsers = parser.add_subparsers(dest='command', help='Command to execute')

    # ========== Inbounds ==========
    inbounds_parser = subparsers.add_parser('inbounds', help='Manage inbounds')
    inbounds_sub = inbounds_parser.add_subparsers(dest='subcommand')

    # inbounds list
    inbounds_list = inbounds_sub.add_parser('list', help='List all inbounds')

    # inbounds get
    inbounds_get = inbounds_sub.add_parser('get', help='Get inbound details')
    inbounds_get.add_argument('inbound_id', type=int, help='Inbound ID')
    inbounds_get.add_argument('--show-clients', action='store_true', help='Show client list')
    inbounds_get.add_argument('--limit', type=int, default=10, help='Limit clients shown (default: 10)')

    # inbounds delete
    inbounds_delete = inbounds_sub.add_parser('delete', help='Delete an inbound')
    inbounds_delete.add_argument('inbound_id', type=int, help='Inbound ID')
    inbounds_delete.add_argument('-y', '--yes', action='store_true', help='Skip confirmation')

    # ========== Clients ==========
    clients_parser = subparsers.add_parser('clients', help='Manage clients')
    clients_sub = clients_parser.add_subparsers(dest='subcommand')

    # clients list
    clients_list = clients_sub.add_parser('list', help='List clients in an inbound')
    clients_list.add_argument('inbound_id', type=int, help='Inbound ID')
    clients_list.add_argument('--search', help='Search by email')
    clients_list.add_argument('--limit', type=int, help='Limit results')

    # clients add
    clients_add = clients_sub.add_parser('add', help='Add a client')
    clients_add.add_argument('inbound_id', type=int, help='Inbound ID')
    clients_add.add_argument('email', help='Client email')
    clients_add.add_argument('--uuid', help='Client UUID (auto-generated if not provided)')
    clients_add.add_argument('--limit-ip', type=int, help='IP limit')
    clients_add.add_argument('--total-gb', type=int, help='Total GB limit')
    clients_add.add_argument('--expiry', type=int, help='Expiry timestamp (ms)')
    clients_add.add_argument('--disabled', action='store_true', help='Create disabled')

    # clients batch-add
    clients_batch_add = clients_sub.add_parser('batch-add', help='Batch add clients from JSON file')
    clients_batch_add.add_argument('inbound_id', type=int, help='Inbound ID')
    clients_batch_add.add_argument('clients_file', help='JSON file with client array')
    clients_batch_add.add_argument('--replace', action='store_true', help='Replace existing clients')

    # clients batch-sync
    clients_batch_sync = clients_sub.add_parser('batch-sync', help='Batch sync to all VLESS inbounds')
    clients_batch_sync.add_argument('clients_file', help='JSON file with client array')
    clients_batch_sync.add_argument('--email-suffix', default='_{inbound_id}', help='Email suffix template')

    # clients delete
    clients_delete = clients_sub.add_parser('delete', help='Delete a client')
    clients_delete.add_argument('inbound_id', type=int, help='Inbound ID')
    clients_delete.add_argument('email', help='Client email')
    clients_delete.add_argument('-y', '--yes', action='store_true', help='Skip confirmation')

    # ========== Clone ==========
    clone_parser = subparsers.add_parser('clone', help='Clone/export/import inbounds')
    clone_sub = clone_parser.add_subparsers(dest='subcommand')

    # clone inbound
    clone_inbound = clone_sub.add_parser('inbound', help='Clone inbound to another node')
    clone_inbound.add_argument('inbound_id', type=int, help='Source inbound ID')
    clone_inbound.add_argument('target_url', help='Target node URL')
    clone_inbound.add_argument('target_user', help='Target username')
    clone_inbound.add_argument('target_pass', help='Target password')
    clone_inbound.add_argument('--port', type=int, help='New port for cloned inbound')
    clone_inbound.add_argument('--remark', help='New remark for cloned inbound')

    # clone export
    clone_export = clone_sub.add_parser('export', help='Export inbound to JSON file')
    clone_export.add_argument('inbound_id', type=int, help='Inbound ID')
    clone_export.add_argument('-o', '--output', help='Output file (default: inbound_N_export.json)')

    # clone import
    clone_import = clone_sub.add_parser('import', help='Import inbound from JSON file')
    clone_import.add_argument('input_file', help='Input JSON file')
    clone_import.add_argument('--port', type=int, help='Override port')
    clone_import.add_argument('--remark', help='Override remark')

    # ========== Server ==========
    server_parser = subparsers.add_parser('server', help='Server management')
    server_sub = server_parser.add_subparsers(dest='subcommand')

    # server status
    server_status = server_sub.add_parser('status', help='Get server status')

    # server restart
    server_restart = server_sub.add_parser('restart', help='Restart Xray service')
    server_restart.add_argument('-y', '--yes', action='store_true', help='Skip confirmation')

    # server online
    server_online = server_sub.add_parser('online', help='List online clients')

    # Parse args
    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        sys.exit(1)

    # Initialize client
    try:
        client = XUIClient(
            args.url,
            args.username,
            args.password,
            verify_ssl=not args.no_verify_ssl
        )
        client.login()
    except AuthenticationError as e:
        print(f"✗ Authentication failed: {e}")
        sys.exit(1)
    except APIError as e:
        print(f"✗ API error: {e}")
        sys.exit(1)

    # Initialize CLI
    cli = CLI(client)

    # Route to command
    try:
        if args.command == 'inbounds':
            if args.subcommand == 'list':
                cli.cmd_inbounds_list(args)
            elif args.subcommand == 'get':
                cli.cmd_inbounds_get(args)
            elif args.subcommand == 'delete':
                cli.cmd_inbounds_delete(args)

        elif args.command == 'clients':
            if args.subcommand == 'list':
                cli.cmd_clients_list(args)
            elif args.subcommand == 'add':
                cli.cmd_clients_add(args)
            elif args.subcommand == 'batch-add':
                cli.cmd_clients_batch_add(args)
            elif args.subcommand == 'batch-sync':
                cli.cmd_clients_batch_sync(args)
            elif args.subcommand == 'delete':
                cli.cmd_clients_delete(args)

        elif args.command == 'clone':
            if args.subcommand == 'inbound':
                cli.cmd_clone_inbound(args)
            elif args.subcommand == 'export':
                cli.cmd_clone_export(args)
            elif args.subcommand == 'import':
                cli.cmd_clone_import(args)

        elif args.command == 'server':
            if args.subcommand == 'status':
                cli.cmd_server_status(args)
            elif args.subcommand == 'restart':
                cli.cmd_server_restart(args)
            elif args.subcommand == 'online':
                cli.cmd_server_online(args)

    except NotFoundError as e:
        print(f"✗ Not found: {e}")
        sys.exit(1)
    except APIError as e:
        print(f"✗ API error: {e}")
        sys.exit(1)
    except Exception as e:
        print(f"✗ Error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == '__main__':
    main()
