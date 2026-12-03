# Utilisation for right-sizing

Right-sizing reads one CSV per month:

```
resource,vcpus,memory_gb,cpu_p95,mem_p95,days_observed
```

`resource` must match the instance, droplet or server name on the bill. With node_exporter on every machine and an `instance_name` label added at scrape time, these queries give the numbers over a 30-day window (run them at the end of the month):

```promql
# cpu_p95: 95th percentile of 5-minute CPU busy fraction
quantile_over_time(0.95,
  (1 - avg by (instance_name) (rate(node_cpu_seconds_total{mode="idle"}[5m])))[30d:5m])

# mem_p95: 95th percentile of memory in use
quantile_over_time(0.95,
  (1 - node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes)[30d:5m])

# vcpus / memory_gb
count by (instance_name) (node_cpu_seconds_total{mode="idle"})
max by (instance_name) (node_memory_MemTotal_bytes) / 2^30

# days_observed: days with data in the window
count_over_time(up{job="node"}[30d:1d])
```

Why p95 and not the average: blockchain nodes sit mostly idle and then need the headroom during a resync, a reorg or a traffic spike. An average would make almost every node look oversized.

Why memory counts as much as CPU: archive and validator nodes are usually memory-bound (state cache), so a machine with idle CPU and 90% memory in use is not a candidate.
