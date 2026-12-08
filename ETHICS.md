# Ethics and responsible use

PROWL is a tool for reviewing a wireless survey you ran yourself. This note says what it does and
does not do, and what it leaves to you.

## Passive survey only

PROWL reads capture files you already have: airodump-ng increments and a separate GPS track. It
does not transmit, inject, deauthenticate, associate or connect to anything, and it does not
capture anything itself. Its network access is limited to the map tiles the map view requests, and
the app works without them.

## Follow local law

The law on listening to wireless signals, recording location, and handling what you collect varies
by country, region and circumstance. Whether and where you may run a survey, and what you may do
with the result, is your responsibility. Check the rules that apply to you before you capture, and
before you share anything PROWL produces.

## No traffic content

PROWL stores management-frame metadata: network names, addresses, channels, signal strength,
encryption settings, vendor names resolved from a local table, and positions taken from your GPS
track. It does not read, keep or display the payload of anyone's traffic.

## Probe redaction

A client's probe requests name the networks its owner has joined before. A list of them can point
to homes, workplaces and habits, so probes are the most sensitive field PROWL holds.

- The views show probed network names by default. One switch in the filter bar hides them
  everywhere in the app.
- Exports and reports never carry probes, whatever the switch says, and they record that they were
  redacted.
- Probes from a randomized client are withheld by the server and never listed.

Treat a screen showing probes as sensitive. Do not share a screenshot of one.

## Your data

A session holds the addresses of devices that were near your route and the positions where they
were seen. Keep it private, and do not publish it. This repository holds only invented
demonstration data.

## No warranty

PROWL is provided as is, without warranty of any kind. See sections 15 and 16 of [LICENSE](LICENSE)
for the full terms. Some positions are estimates, and the map flags each estimated one with its tier and
error radius. Do not rely on a position for anything where being wrong has consequences.
