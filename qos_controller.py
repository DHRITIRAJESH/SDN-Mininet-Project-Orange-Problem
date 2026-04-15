"""
QoS Priority Controller using POX OpenFlow Controller
======================================================
Traffic priority levels:
  - ICMP (ping):  Priority 200  — High   (network control/monitoring)
  - TCP traffic:  Priority 100  — Medium (interactive/web traffic)
  - UDP traffic:  Priority 50   — Low    (best-effort / bulk data)
  - Default:      Priority 10   — Fallback

How it works:
  1. Switch connects → controller installs a table-miss rule (send to controller)
  2. First packet of each flow → packet_in event fires
  3. Controller inspects: src/dst IP, protocol type (ICMP/TCP/UDP)
  4. Installs a specific flow rule with matching priority
  5. Future packets of same flow are handled by the switch directly (no controller)
"""

from pox.core import core
import pox.openflow.libopenflow_01 as of
from pox.lib.util import dpid_to_str
from pox.lib.packet.ethernet import ethernet
from pox.lib.packet.ipv4 import ipv4
from pox.lib.packet.icmp import icmp
from pox.lib.packet.tcp import tcp
from pox.lib.packet.udp import udp
import time

log = core.getLogger()

# ── Priority constants ──────────────────────────────────────────────────────
PRIORITY_ICMP    = 200   # Highest: control/ping traffic
PRIORITY_TCP     = 100   # Medium: HTTP, SSH, etc.
PRIORITY_UDP     = 50    # Low: bulk/video streaming
PRIORITY_DEFAULT = 10    # Fallback for everything else

# Flow idle timeout in seconds (flow removed if no packets for this long)
FLOW_IDLE_TIMEOUT = 30
FLOW_HARD_TIMEOUT = 120


class QoSController(object):
    """
    One instance of this class is created per connected switch.
    Handles packet_in events and installs prioritised flow rules.
    """

    def __init__(self, connection):
        self.connection = connection
        self.dpid = dpid_to_str(connection.dpid)  # Switch ID as string
        self.mac_to_port = {}                      # MAC address → port table (learning switch)
        self.flow_stats = {                        # Track how many rules installed per type
            'icmp': 0, 'tcp': 0, 'udp': 0, 'default': 0
        }

        # Register to receive packet_in events from this switch
        connection.addListeners(self)

        # Install the default table-miss rule: send unknown packets to controller
        self._install_table_miss_rule()

        log.info("QoS Controller attached to switch %s" % self.dpid)

    def _install_table_miss_rule(self):
        """
        Install a low-priority rule so unmatched packets are sent to the controller.
        This is the OpenFlow 'table miss' entry — required for any learning behaviour.
        """
        msg = of.ofp_flow_mod()
        msg.priority = 1          # Lowest priority — only matches if nothing else does
        msg.actions.append(of.ofp_action_output(port=of.OFPP_CONTROLLER))
        self.connection.send(msg)

    def _get_protocol_info(self, packet):
        """
        Inspect a parsed packet and return (protocol_name, priority, ip_packet).
        Returns ('unknown', PRIORITY_DEFAULT, None) if not IP.
        """
        ip_pkt = packet.find('ipv4')
        if ip_pkt is None:
            return 'unknown', PRIORITY_DEFAULT, None

        if ip_pkt.find('icmp') is not None:
            return 'icmp', PRIORITY_ICMP, ip_pkt
        elif ip_pkt.find('tcp') is not None:
            return 'tcp', PRIORITY_TCP, ip_pkt
        elif ip_pkt.find('udp') is not None:
            return 'udp', PRIORITY_UDP, ip_pkt
        else:
            return 'ip_other', PRIORITY_DEFAULT, ip_pkt

    def _install_flow_rule(self, src_mac, dst_mac, src_ip, dst_ip,
                           proto_name, priority, out_port, in_port):
        """
        Build and send an ofp_flow_mod message to the switch.

        Match fields: in_port + src/dst MAC + IP protocol type
        Action:       output to the resolved output port
        """
        msg = of.ofp_flow_mod()
        msg.priority = priority
        msg.idle_timeout = FLOW_IDLE_TIMEOUT
        msg.hard_timeout = FLOW_HARD_TIMEOUT

        # ── Match section ──
        msg.match.in_port = in_port
        msg.match.dl_src = src_mac          # Source MAC
        msg.match.dl_dst = dst_mac          # Destination MAC
        msg.match.dl_type = 0x0800          # IPv4 EtherType

        # Set IP protocol number based on traffic type
        if proto_name == 'icmp':
            msg.match.nw_proto = 1          # ICMP protocol number
        elif proto_name == 'tcp':
            msg.match.nw_proto = 6          # TCP protocol number
        elif proto_name == 'udp':
            msg.match.nw_proto = 17         # UDP protocol number

        # ── Action section ──
        msg.actions.append(of.ofp_action_output(port=out_port))

        self.connection.send(msg)
        self.flow_stats[proto_name if proto_name in self.flow_stats else 'default'] += 1

        log.info("[Switch %s] Installed %s flow rule: %s→%s  priority=%d  out_port=%d"
                 % (self.dpid, proto_name.upper(), src_ip, dst_ip, priority, out_port))

    def _handle_PacketIn(self, event):
        """
        Called every time the switch sends a packet to the controller.
        This happens when no existing flow rule matches the packet.

        Steps:
          1. Learn the source MAC → port mapping
          2. Determine output port (flood if unknown destination)
          3. Identify protocol and priority
          4. Install flow rule for future packets
          5. Forward this first packet
        """
        packet   = event.parsed        # The parsed Ethernet frame
        in_port  = event.port          # Port the packet arrived on
        dpid     = event.dpid          # Switch datapath ID

        if not packet.parsed:
            log.warning("Ignoring incomplete packet")
            return

        # ── Step 1: Learn MAC → port mapping ──
        self.mac_to_port[packet.src] = in_port

        # ── Step 2: Resolve output port ──
        if packet.dst in self.mac_to_port:
            out_port = self.mac_to_port[packet.dst]
        else:
            out_port = of.OFPP_FLOOD    # Unknown destination → flood

        # ── Step 3: Identify protocol ──
        proto_name, priority, ip_pkt = self._get_protocol_info(packet)

        src_ip = str(ip_pkt.srcip) if ip_pkt else "N/A"
        dst_ip = str(ip_pkt.dstip) if ip_pkt else "N/A"

        log.info("[Switch %s] packet_in: %s  proto=%s  priority=%d  %s→%s  port %d→%d"
                 % (self.dpid, packet.src, proto_name, priority,
                    src_ip, dst_ip, in_port, out_port))

        # ── Step 4: Install flow rule (only for known dst and IP traffic) ──
        if out_port != of.OFPP_FLOOD and ip_pkt is not None:
            self._install_flow_rule(
                src_mac=packet.src, dst_mac=packet.dst,
                src_ip=src_ip, dst_ip=dst_ip,
                proto_name=proto_name, priority=priority,
                out_port=out_port, in_port=in_port
            )

        # ── Step 5: Forward this first packet ──
        msg = of.ofp_packet_out()
        msg.data = event.ofp            # The original OpenFlow message
        msg.in_port = in_port
        msg.actions.append(of.ofp_action_output(port=out_port))
        self.connection.send(msg)

    def _handle_ConnectionDown(self, event):
        """Called when switch disconnects from controller."""
        log.info("Switch %s disconnected. Flow stats: %s" % (self.dpid, self.flow_stats))


class QoSLaunch(object):
    """
    Top-level component that POX loads.
    Listens for new switch connections and creates a QoSController for each.
    """

    def __init__(self):
        log.info("QoS Priority Controller starting...")
        core.openflow.addListeners(self)

    def _handle_ConnectionUp(self, event):
        """Called when a new switch connects to the POX controller."""
        log.info("Switch connected: %s" % dpid_to_str(event.dpid))
        QoSController(event.connection)


def launch():
    """
    POX entry point — called when you run:
      ./pox.py qos_controller
    """
    core.registerNew(QoSLaunch)
