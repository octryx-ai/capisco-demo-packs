# Industrial Intelligence: the pack at a glance

A plant control room for a fictional manufacturer. One workspace, Plant Operations, from the control room wall down to one machine. Every view below comes from a fresh install of this pack on an empty Capisco, with the pack's own data.

Setup, data sources and the steps to build it yourself are in the [README](README.md).

## Contents

- [Control room](#control-room)
- [Sites and lines](#sites-and-lines)
- [Machine 360: overview](#machine-360-overview)
- [Machine 360: sensors](#machine-360-sensors)
- [Machine 360: work](#machine-360-work)
- [Reliability analysis: health](#reliability-analysis-health)
- [Reliability analysis: failures](#reliability-analysis-failures)
- [Rule quality](#rule-quality)
- [Reliability analysis: segments](#reliability-analysis-segments)
- [Maintenance plan](#maintenance-plan)
- [Alert triage](#alert-triage)
- [Work orders](#work-orders)

## Control room

Plant hierarchy as navigation, healthy-hours gauge, OEE against targets, the state timeline of every machine, daily activity, alerts by hour and week over week.

![Control room](docs/screenshots/01-control-room.webp)

## Sites and lines

Site map, plant tree and the network of lines and assets with icons and status.

![Sites and lines](docs/screenshots/10-sites-lines.webp)

## Machine 360: overview

Equipment sheet of one machine: details, sensor profile, risk gauge and milestones.

![Machine 360: overview](docs/screenshots/07-m360-overview.webp)

## Machine 360: sensors

Sensor bands and risk over time for the selected machine.

![Machine 360: sensors](docs/screenshots/08-m360-sensors.webp)

## Machine 360: work

Alerts, work orders and decisions of the machine.

![Machine 360: work](docs/screenshots/09-m360-work.webp)

## Reliability analysis: health

OEE losses, risk distribution and the health index of every machine.

![Reliability analysis: health](docs/screenshots/02-health.webp)

## Reliability analysis: failures

Failures by day and mode, sensor values at failure, the flow from site and line to failure mode, failure rate by type, torque against speed, hits to work done and tool wear at failure.

![Reliability analysis: failures](docs/screenshots/03-failures.webp)

## Rule quality

How well the alert rules separate real failures from noise.

![Rule quality](docs/screenshots/04-rules.webp)

## Reliability analysis: segments

Comparison by site, line, machine type and product quality.

![Reliability analysis: segments](docs/screenshots/06-segments.webp)

## Maintenance plan

Open work per machine on a gantt, backlog and decisions.

![Maintenance plan](docs/screenshots/05-maintenance.webp)

## Alert triage

Open alerts as a work queue; every action runs a workflow.

![Alert triage](docs/screenshots/11-alert-triage.webp)

## Work orders

Work orders with the approval workflow that writes the decision back.

![Work orders](docs/screenshots/12-work-orders.webp)
