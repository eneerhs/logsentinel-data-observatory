# Data source and provenance

NASA Kennedy Space Center HTTP access logs, August 1995. Collected by Jim Dumoulin and contributed to the Internet Traffic Archive by Martin Arlitt and Carey Williamson.

- Original description: https://ita.ee.lbl.gov/html/contrib/NASA-HTTP.html
- HTTPS mirror repository: https://github.com/greymd/NASA-HTTP
- Actual download: https://raw.githubusercontent.com/greymd/NASA-HTTP/main/NASA_access_log_Aug95.gz
- SHA-256: `14995aed0ba4558ab832613ebea9a3ef2d87cb4297fc67f5694e0032bbb6b788`
- Inspected on 14 December 2026. No defects were injected into the NASA file.

The archive states: “The traces may be freely redistributed.” It also requests analysis of general traffic patterns only. This project drops visitor identifiers, removes query strings, and does not analyze or identify people. Raw source files are not committed. Examples use `[visitor]` and redact query values. The tiny included `sample_access.log` is synthetic and is clearly separate from the real source.

The source description has inconsistent duration and request-total prose, and its prose timestamp format differs from the actual Common Log Format bytes. The implementation uses the file's observed format `[01/Aug/1995:00:00:01 -0400]`, measured line counts and parsed timestamps. The full file has 1,569,898 physical lines. Accepted UTC dates span 1995-08-01 through 1995-09-01; the edge days are partial because the original offset is -0400.

The archive reports no accesses during a Hurricane Erin shutdown from local 01/Aug/1995 14:52:01 to 03/Aug/1995 04:36:13. Missing observations stay missing. The dashboard does not convert gaps into zero traffic or infer a precise uptime percentage.

This is historical teaching data, not current NASA availability evidence. The checksum guard rejects a changed mirror instead of silently changing the presentation's evidence.
