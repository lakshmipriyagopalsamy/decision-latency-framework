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

## Option A: GitHub + Zenodo (recommended; every release gets a DOI automatically)

1. Create a **public** GitHub repository (for example `decision-latency-framework`) and push this folder:

   ```bash
   git init && git add . && git commit -m "Decision Latency Framework v1.0.0"
   git branch -M main
   git remote add origin https://github.com/<you>/decision-latency-framework.git
   git push -u origin main
   ```

2. Sign in at https://zenodo.org with your GitHub account (or link GitHub under *Account → Linked accounts*).
3. Go to *Account → GitHub*, find the repository and switch it **On**.
4. On GitHub, create a release: *Releases → Draft a new release → tag `v1.0.0` → Publish*.
5. Within a few minutes Zenodo archives the release and mints two DOIs:
   - a **version DOI** for v1.0.0, and
   - a **concept DOI** that always resolves to the latest version. Use this one in citations.
6. Copy the concept DOI into `CITATION.cff` (`doi:`), `PLAYBOOK.md` §8 (replace `zenodo.XXXXXXX`) and the README. Optionally add the Zenodo badge to the README. Commit, and tag `v1.0.1` if you want the archive to include the DOI.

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
