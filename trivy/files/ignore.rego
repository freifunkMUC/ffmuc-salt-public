package trivy

import rego.v1

default ignore := false

# Kernel headers: no kernel runs in a container, the CVEs are not reachable.
ignore if input.PkgName == "linux-libc-dev"

# cross-spawn command injection that exists on Windows only; we run Linux images.
ignore if {
	input.PkgName == "cross-spawn"
	input.VulnerabilityID == "CVE-2026-137199"
}
