"""
Custom Mininet Topology for QoS Project
=======================================
Creates a simple star topology:
  - 1 OpenFlow switch (s1)
  - 4 hosts (h1, h2, h3, h4)
  - All hosts connected to s1
  - Remote POX controller at 127.0.0.1:6633
"""

from mininet.net import Mininet
from mininet.node import RemoteController, OVSSwitch
from mininet.topo import Topo
from mininet.link import TCLink
from mininet.log import setLogLevel, info
from mininet.cli import CLI


class QoSTopology(Topo):
    """
    Star topology with bandwidth-limited links to observe QoS effects.
    TCLink allows us to set bandwidth, delay, and loss per link.
    """

    def build(self):
        # Add the central switch
        s1 = self.addSwitch('s1')

        # Add 4 hosts
        # h1 and h2 are "high priority" senders (will send ICMP/TCP)
        # h3 and h4 are "low priority" senders (will send UDP)
        h1 = self.addHost('h1', ip='10.0.0.1/24', mac='00:00:00:00:00:01')
        h2 = self.addHost('h2', ip='10.0.0.2/24', mac='00:00:00:00:00:02')
        h3 = self.addHost('h3', ip='10.0.0.3/24', mac='00:00:00:00:00:03')
        h4 = self.addHost('h4', ip='10.0.0.4/24', mac='00:00:00:00:00:04')

        # Add links with bandwidth limit (10 Mbps each)
        # bw=10 means 10 Mbps; delay='5ms' adds 5ms latency
        self.addLink(h1, s1, bw=10, delay='5ms')
        self.addLink(h2, s1, bw=10, delay='5ms')
        self.addLink(h3, s1, bw=10, delay='5ms')
        self.addLink(h4, s1, bw=10, delay='5ms')


def run_topology():
    """Start the network and open the Mininet CLI."""
    setLogLevel('info')

    topo = QoSTopology()
    net = Mininet(
        topo=topo,
        controller=RemoteController('c0', ip='127.0.0.1', port=6633),
        switch=OVSSwitch,
        link=TCLink,          # Use TCLink for bandwidth/delay control
        autoSetMacs=False
    )

    net.start()
    info("*** Network started. Controller must be running separately.\n")
    info("*** Hosts: h1=10.0.0.1, h2=10.0.0.2, h3=10.0.0.3, h4=10.0.0.4\n")

    CLI(net)    # Opens the Mininet command-line interface
    net.stop()


if __name__ == '__main__':
    run_topology()
