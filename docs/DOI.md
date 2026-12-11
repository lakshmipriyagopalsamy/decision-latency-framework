# Getting a DOI for this toolkit and playbook

The paper already has a DOI (`10.52783/jisem.v11i2s.14423`). This guide gets a **separate, citable DOI for the software and playbook** through Zenodo, a free archive run by CERN. Others can then cite the exact version they used, and the paper and toolkit link to each other.

Everything Zenodo needs is already in the repository:

- `.zenodo.json`: title, author, licence, keywords, and the `isSupplementTo` link to the paper's DOI.
- `CITATION.cff`: powers GitHub's "Cite this repository" button.
- `LICENSE` (MIT, code) and `LICENSE-CC-BY-4.0.md` (playbook, docs, scenarios).

## Before you start (5 minutes)

1. **ORCID iD.** If you do not have one, register free at https://orcid.org. Add it to `CITATION.cff` (uncomment the `orcid:` line) and to `.zenodo.json` (`"orcid": "0000-0000-0000-0000"` inside the creator).
2. **Check affiliation.** The files say "Independent Researcher", matching the paper. Keep it unless you intend otherwise. The toolkit was developed in a personal capacity, and if this becomes part of a paid or advisory role, check your employer's outside-activity policy first.
3. **Read the playbook and scenarios once more.** A DOI is permanent: you can publish new versions, but a published version cannot be deleted.

## Current status

The repository is connected to Zenodo through GitHub, and every published GitHub release is archived automatically.

| | DOI |
|---|---|
| Concept DOI (always the newest version; use in general citations) | [10.5281/zenodo.25078155](https://doi.org/10.5281/zenodo.25078155) |
| v1.0.2 | [10.5281/zenodo.25079125](https://doi.org/10.5281/zenodo.25079125) |
| v1.0.1 | [10.5281/zenodo.25078722](https://doi.org/10.5281/zenodo.25078722) |

## Releasing a new version

1. Update the version in `declat/__init__.py`, `pyproject.toml`, `CITATION.cff` (`version`, `date-released`), `.zenodo.json`, the footer of `web/index.html` and the citation in `PLAYBOOK.md` §8, and date the `CHANGELOG.md` entry.
2. Run `python tools/make_golden.py --check`, `pytest` and `node tools/check_js_parity.mjs`, then commit and push. Wait for CI to pass.
3. On GitHub, create a release: *Releases → Draft a new release → tag `vX.Y.Z` → Publish*.
4. Within a few minutes Zenodo archives the release and mints a new version DOI under the same concept DOI. Add the version DOI to the table above and to `PLAYBOOK.md` §8. Each archive contains the repository as it was at its tag, so DOIs added after a release appear in the next archive.

## Option B: direct upload to Zenodo (no GitHub)

1. Create a zip of this folder (exclude `.git`, `__pycache__` and virtual environments).
2. At https://zenodo.org choose *New upload*, then add the zip and, optionally, a PDF export of `PLAYBOOK.md`.
3. Fill in the form using the values in `.zenodo.json`. Resource type: *Software*. Under *Related works*, add `10.52783/jisem.v11i2s.14423` with the relation *Is supplement to*.
4. Optionally, click *Reserve DOI* first, so you can put the DOI into `CITATION.cff` and the playbook before you publish.
5. Publish.

## Optional: a separate DOI for the playbook alone

If you want educators to cite the playbook as a document, make a second Zenodo upload with resource type *Publication → Report* (or *Other*). Upload a PDF of `PLAYBOOK.md`, licence CC BY 4.0, with related identifiers *Is supplement to* the paper DOI and *Is documented by* / *References* the software concept DOI.

## After you have the DOI

- Add it to your ORCID record (Zenodo can push it automatically).
- Ask the journal whether they will link the software DOI from the article page.
- Use the DOI in talks, slides and any collaboration agreements. It is the cleanest way to establish authorship and attribution before others build on the framework.
