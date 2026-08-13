# Metric definitions

| Field | Unit | Source | Meaning and caveat |
| --- | ---: | --- | --- |
| `wall_time_seconds` | s | POSIX output from macOS `/usr/bin/time -l -p` | End-to-end measured command duration, including build-tool startup and reporting. The parser consumes the native `real N.NN` form. |
| `time_user_cpu_seconds` | s | BSD `/usr/bin/time` | User CPU attributed by the OS to the wrapped command and waited-for descendants. A persistent Bazel server may not be fully attributed here. |
| `time_system_cpu_seconds` | s | BSD `/usr/bin/time` | System CPU with the same attribution caveat. |
| `sampled_tree_cpu_seconds` | s | Repeated `ps` snapshots | Approximate accumulated CPU across the observed command tree and discovered Bazel server. Short-lived processes can be undercounted. |
| `maximum_process_rss_bytes` | bytes | BSD `/usr/bin/time` | Maximum RSS reported for a process in the wrapped command accounting. Not aggregate concurrent memory. |
| `peak_tree_rss_bytes` | bytes | Repeated `ps` snapshots | Largest observed sum of RSS across the sampled process tree. Shared pages may be counted in more than one process. |
| `work_units_executed` | count | Bazel BEP or Xcode Build Timing Summary | Bazel actions executed; for Xcode, timing-summary compile/module, archive, and link task totals. Absolute counts are not cross-system equivalent. |
| `compile_tasks_executed` | count | Bazel BEP or Xcode Build Timing Summary | Swift compile/module work observed by that build system's instrumentation. The summary avoids duplicate raw-log driver/detail lines. |
| `native_remote_cache_hits` | count or null | Bazel BEP runner counts | Remote action-cache hits when configured. Null for XCBuild. Local work avoided is represented separately. |
| `work_reuse_ratio` | fraction | Analysis | `max(0, 1 - trial work units / system median clean work units)`. Compare scenarios within a system. |
| `build_output_bytes` | bytes | Generated products tree | Logical file sizes below Bazel's `bazel-bin` or XCBuild's `Build/Products/Debug`. It is not allocated disk blocks or total cache size. |
| `final_product_bytes` | bytes | Final executable | Logical size of `BenchmarkApp`. |
| `build_tool_wall_time_seconds` | s or null | Bazel BEP | Bazel's internal wall-time metric. |
| `build_tool_cpu_time_seconds` | s or null | Bazel BEP | Bazel's internal CPU metric. Preserve alongside OS measurements. |
| `action_cpu_time_seconds` | s or null | Bazel BEP action summary | CPU accumulated for action mnemonics present in the summary. |
| `thermal.maximum_state` | ordinal | Foundation `ProcessInfo` | Maximum observed OS thermal-pressure state, not a temperature. |

Each successful trial also records `product_validation`: whether the executable
exists, its SHA-256, its exit status, and stdout. These are validity evidence,
not performance metrics; executable runtime is outside the measured build.

Raw fields are authoritative. Summary files may round values only for display.
