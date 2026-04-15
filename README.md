# SDN QoS Priority Controller

An SDN-based QoS solution using a **POX controller** and **Mininet**. Traffic is
classified by protocol and assigned priority flow rules via OpenFlow so that
control traffic (ICMP) is always serviced before bulk data (UDP).

---

## Traffic Priority Table

| Traffic Type | Protocol | Priority | Use Case               |
|-------------|----------|----------|------------------------|
| ICMP        | 1        | 200      | Ping / network control |
| TCP         | 6        | 100      | HTTP, SSH, interactive |
| UDP         | 17       | 50       | Bulk / video streaming |
| Default     | —        | 10       | Fallback catch-all     |

---

## Architecture

```
[POX Controller] ← OpenFlow channel → [OVS Switch s1]
                                            |
                        ┌──────────┬────────┴────────┬──────────┐
                       h1        h2                 h3         h4
                   10.0.0.1  10.0.0.2           10.0.0.3   10.0.0.4
```

---

## Project Files

```
qos-project/
├── qos_controller.py   ← POX controller (packet_in + flow rule logic)
├── topology.py         ← Mininet star topology with TCLink
├── test_scenarios.py   ← Automated test helper
└── README.md
```

---

## Setup & Prerequisites

```bash
sudo apt-get install -y mininet iperf wireshark tcpdump
git clone https://github.com/noxrepo/pox.git ~/pox
cp ~/qos-project/qos_controller.py ~/pox/ext/
```

---

## Section 1 — Setup

### Screenshot 1 · Mininet Topology Running

sudo python3 topology.py

Mininet creates a star topology: hosts h1–h4 connected to switch `s1` over
10 Mbps / 5 ms TCLinks, then drops into the Mininet CLI.

<img width="940" height="232" alt="image" src="https://github.com/user-attachments/assets/92e7f84d-f6c8-4e2d-814f-82d9c0ae308b" />

**Proves:** 
Topology created 
Controller connection ready

---

### Screenshot 2 · POX Controller Running


cd ~/pox
sudo python3 pox.py log.level --DEBUG openflow.of_01 qos_controller


The QoS controller module loads and the OpenFlow listener starts on port 6633.

<img width="940" height="413" alt="image" src="https://github.com/user-attachments/assets/a040c5da-3780-400a-bfa8-b94c5a4194f7" />

**Proves:** 
Controller–switch interaction established

> **Note:** If port 6633 is already in use, stop any existing controller or pass
> `openflow.of_01 --port=<port>` to use an alternate port.

---

## Section 2 — Flow Rule Installation

### Screenshot 3 · ICMP — High Priority (200)


mininet> h1 ping -c 4 h2
mininet> sh ovs-ofctl dump-flows s1


A `packet_in` event for the first ICMP packet causes the controller to push a
`priority=200` flow rule; all subsequent ICMP packets are handled in hardware.

<img width="940" height="172" alt="image" src="https://github.com/user-attachments/assets/8abc78af-66d1-41ba-b6da-c33c2c2f6ea6" />

**Proves:** 
packet_in` handled 
Match-action ICMP rule installed

---

### Screenshot 4 · TCP — Medium Priority (100)


mininet> h2 iperf -s &
mininet> h1 iperf -c 10.0.0.2 -t 10
mininet> sh ovs-ofctl dump-flows s1


<img width="940" height="172" alt="image" src="https://github.com/user-attachments/assets/2ffcfb4b-8e4e-44f4-8860-dbe3e26d17ae" />

**Proves:** 
TCP flow rule `priority=100` installed 
Full-duplex throughput verified

---

### Screenshot 5 · UDP — Low Priority (50)


mininet> h4 iperf -s -u &
mininet> h3 iperf -c 10.0.0.4 -u -t 10 -b 5M
mininet> sh ovs-ofctl dump-flows s1


<img width="940" height="706" alt="image" src="https://github.com/user-attachments/assets/f5f8e705-d056-4892-9540-6752f4a4196c" />

**Proves:** 
UDP flow rule `priority=50` installed 
Bulk traffic classified correctly

---

## Section 3 — Performance / QoS Proof

### Screenshot 6 · Normal Ping Latency (Baseline)


mininet> h1 ping -c 20 h2


Baseline round-trip time with no competing traffic.

<img width="940" height="732" alt="image" src="https://github.com/user-attachments/assets/01d09361-a790-43ce-b415-102162a97dbc" />

**Baseline RTT:** ~21–23 ms (2 × 5 ms link delay + switch overhead)

---

### Screenshot 7 · Ping During UDP Flood

mininet> h4 iperf -s -u &
mininet> h3 iperf -c 10.0.0.4 -u -b 9M -t 30 &
mininet> h1 ping -c 20 h2


ICMP traffic continues at normal latency even while h3→h4 saturates the link
with a 9 Mbps UDP flood, demonstrating that the `priority=200` rule protects
control-plane traffic.

<img width="940" height="953" alt="image" src="https://github.com/user-attachments/assets/334128a4-c4c4-4ef6-a6ed-53b75efbc145" />

**Key observation:** ICMP latency unchanged under load — QoS priority is working

---

### Screenshot 8 · Flow Statistics


mininet> sh ovs-ofctl dump-flows s1
mininet> sh ovs-ofctl dump-aggregate s1
mininet> sh ovs-ofctl dump-ports s1


Accumulated `packet_count`, `byte_count`, and per-port rx/tx statistics confirm
that traffic is genuinely flowing through the installed priority rules.

<img width="940" height="308" alt="image" src="https://github.com/user-attachments/assets/1d7ab787-3345-4cf2-a3b0-401d38e988ef" />

**Proves:** 
Traffic is flowing through rules 
Counters increment as expected

---

## Section 4 — Wireshark Packet Capture

Wireshark was run on interface `s1-eth1` to capture live traffic for each protocol.

sudo wireshark &
# Select interface: s1-eth1


### Screenshot 9a · ICMP Capture

Filter: `icmp`

<img width="940" height="493" alt="image" src="https://github.com/user-attachments/assets/d572c29f-2aa4-4a62-b630-a3c34ecafe4f" />

---

### Screenshot 9b · TCP Capture

Filter: `tcp`

<img width="940" height="494" alt="image" src="https://github.com/user-attachments/assets/71a5c754-40ab-409d-a333-11a877ad2848" />

---

### Screenshot 9c · UDP Capture

Filter: `udp`

<img width="940" height="491" alt="image" src="https://github.com/user-attachments/assets/793f6fc6-e828-430f-922b-3c3dcbc0f635" />

**Proves:** All three protocol classes are present on the wire and correctly identified

---

## Section 5 — Controller Logs

POX Debug Logs

The POX controller logs every `packet_in` event and confirms each flow rule installation.

Expected log lines:

```
INFO:qos_controller:QoS Priority Controller starting...
INFO:core:POX 0.7.0 (gar) is up.
DEBUG:...  Installed ICMP flow rule priority=200
DEBUG:...  Installed TCP  flow rule priority=100
DEBUG:...  Installed UDP  flow rule priority=50
```

**Proves:** 
packet_in` events logged 
Flow rule installation confirmed per protocol

---

## Automated Test Helper

mininet> py exec(open('/root/qos-project/test_scenarios.py').read())
mininet> py scenario1_ping_priority(net)
mininet> py scenario2_throughput(net)


---

## Expected Flow Table

```
priority=200,icmp  ... actions=output:<port>
priority=100,tcp   ... actions=output:<port>
priority=50,udp    ... actions=output:<port>
priority=1         ... actions=CONTROLLER
```

---

## References

- POX documentation: https://noxrepo.github.io/pox-doc/html/
- OpenFlow 1.0 spec: https://opennetworking.org
- Mininet docs: http://mininet.org
- Open vSwitch: https://www.openvswitch.org
