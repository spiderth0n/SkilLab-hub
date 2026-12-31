# Style-twin custom package flow

**Status: skeleton, on the SkilLab-hub-V2 branch.** V2 changes reach stable main only through pull requests.

Step 4 of the [style-twin pipeline](https://github.com/spiderth0n/SkilLab/blob/SkilLabV2/docs/style-twin/README.md).
After the user confirms or edits their profile and skills in the Router dashboard step
([SkilLab-Router-V2](https://github.com/spiderth0n/SkilLab-Router/tree/SkilLab-Router-V2)), the confirmed skills
and Style Profile are fed back into SkilLab through the hub and become a **routable custom skill** draft.

```bash
skillab-hub style-twin-draft                                   # sample data
skillab-hub style-twin-draft --request confirmed.json --out styletwin-drafts --name my-style-twin
```

`confirmed.json` is the Router's package handoff:

```json
{"selected_skills": ["..."], "skill_tiers": {"<skill id>": "<tier>"}, "delay_ms": 800,
 "style_profile": {}, "proficiency_vector": {}, "balance_overrides": {}, "name": "..."}
```

`proficiency_vector`, `balance_overrides` and `name` are optional.

## Two checks before anything is written

The Router already runs these. The hub repeats them because this command can be called on its own, and neither has a switch.

- **Balance** (`src/skillab_hub/balance.py`, the same file as in the Router) refuses a selection whose tier mix leans too far one
  way. Limits come from the same config file and `SKILLAB_BALANCE_*` env vars as in the Router, or `--balance max_share=0.9` for one
  draft. The defaults are in the [Router README](https://github.com/spiderth0n/SkilLab-Router/tree/SkilLab-Router-V2#balance).
  The proficiency scores are placeholders today, so its advice is only as good as that vector.
- **Delay.** `delay_ms` in the request, or `--delay-ms`, must be more than 0. It is written to `skill.yaml` as `delay_ms` and to
  `SKILL.md` as an instruction.

If a check fails, the command prints the reason and exits with code 2.

The command writes `<out>/<name>/SKILL.md` and `<out>/<name>/skill.yaml` and ends with next-step suggestions.
Python: `from skillab_hub.styletwin_package import build_draft`.

**Local draft only.** It never publishes, never opens a pull request, never adds the draft to the hub library
and never imports it into SkilLab-SKILLS. Real packaging and release stay paused until the owner says otherwise.
