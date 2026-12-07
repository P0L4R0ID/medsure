# Real Malaysian bill photo check (2026-12-01)

These publicly posted images were downloaded to a temporary directory, run
through local Tesseract only, and removed. They are **not** part of this repo
or a training dataset. Do not send them to a cloud LLM or treat automatic
flags from them as verified findings.

The user-provided Hospital Serdang image below was read in place from Downloads
using local OCR. It was not copied into the repository or sent to Groq.

| Source image | Default pipeline before | After RM-column parser | Remaining issue |
| --- | ---: | ---: | --- |
| [KL private hospital summary](https://cancercaremalaysia.com/2022/11/09/eight-a-half-days-in-a-private-hospital-cost-rm47159-70-worth-it/) | 0 | 12 candidates | OCR misreads some names and amounts; at least one visible row is missed. |
| [Malaysia GP clinic invoice](https://note.com/rinrin_8473/n/n03e1b742602f) | 0 | 6 candidates | Grid lines and multiline descriptions disrupt PSM 6 OCR; some names are garbled. |
| [Pantai Hospital KL photo](https://codeblue.galencentre.org/2024/09/patient-fights-pantai-hospital-kls-rm611-fee-for-superbug-screening/) | 0 | 0 | Hand occlusion and blur scramble OCR header and rows, even at original image resolution. |
| User-provided `1647247457318.jpeg` (Hospital Serdang) | — | 0 | Tesseract produced 74 text lines and recognised parts of CRP, FBC, and creatinine rows, but the Malay multi-column table has no per-row RM prefix and several numbers were garbled. Government-hospital bill: do not apply private-hospital Schedule 13 caps. |

Candidate counts are **not accuracy scores**. For example, the KL image has a
doctor charge that Tesseract reads as RM41,880 rather than the visible
RM11,880. These images have no complete, licensed, manually transcribed ground
truth in the repo. Before using real-world output for patient-facing flags,
add human-reviewed annotations and an OCR confidence/abstention gate.

Parser regression tests cover the three clear-text layouts: a single total
column, a tax/discount table, and a dated payable column. They also require
ambiguous rows to leave quantity and unit price null.
