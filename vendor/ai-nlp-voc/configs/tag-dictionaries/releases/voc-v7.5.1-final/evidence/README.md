# 证据副本

本目录是 release 的**自包含**证据副本。v7.5 曾只引用 `tmp/outputs/` 下的回执，而 `tmp/` 被 `.gitignore` 忽略并会被清理，导致 448 行金标链整体丢失（tuning plan §14.6 F13/F14）。因此每份被 manifest 引用的回执都在此留档。
