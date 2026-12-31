# illustration-picker

[Français](README.fr.md)

A skill for Claude Code and other coding agents that finds illustrations for a slide, a document section or a web page, lets you choose them on a board in your browser, and keeps the credit and licence of each image you keep.

![The choice board](docs/board.png)

*On the left, your presentation; on the right, the images found. The image under the mouse is tried in the real slide; one click chooses it. Images: Metropolitan Museum of Art and Art Institute of Chicago, public domain.*

## How it works

1. **You ask your agent**: "Find an illustration for my slide on survivorship bias." The agent writes one sentence per slot on what the image must show, and plans two or three concepts.
2. **The agent searches** Wikimedia Commons, Openverse (Creative Commons images from Flickr, iNaturalist and others), the Metropolitan Museum and the Art Institute of Chicago, xkcd, Unsplash, Pixabay, and the web pages its own search found. Logos, thumbnails, banners and duplicates are dropped.
3. **You choose on the board**, one slot at a time. Hover an image to try it in its slide, click to choose it. You can crop it, turn it black and white or tint it, discard the ones you do not want, ask for more in the same style, drag an image to another slot, or say that no image is needed. The licence of the image shown is written under the slide: free to use, credit required, non-commercial, rights to check. The agent stars the ones it recommends; it never hides the others. You paste the summary back into the conversation.
4. **The agent records your choice**: each image is copied as `<folder>/<slot>.<ext>`, with your crop and colour, its credit line in `credits.json` and a line in `SOURCES.md`. It warns you about every image whose licence restricts its use.

The board and the messages are in English or French, after your browser and system language.

### Seeing the image in its place

- **A slide**: give the agent your `.pptx`. With PowerPoint on Windows, the board shows your real slides. A slot called `slide-3` is slide 3. Without PowerPoint, the image is shown alone.
- **A web page or an article**: give the agent a screenshot of each place where the image appears (top of the article, list of articles, share card). You choose once and see it everywhere.
- **A set of logos or badges**: several images can be kept for one slot.

## Install

### Claude Code

In Claude Code 2.1.275 or later:

```
/plugin install illustration-picker --marketplace MontaineMarteau/illustration-picker
```

In an older version, two commands:

```
/plugin marketplace add MontaineMarteau/illustration-picker
/plugin install illustration-picker@illustration-picker
```

In the Claude desktop app, plugins are added from the **+** button, then **Add plugins** ([Anthropic documentation](https://code.claude.com/docs/en/plugins/install)).

### Update

Version 2.0.0 replaces the choice board; what changed is in [CHANGELOG.md](CHANGELOG.md). In Claude Code, run `/plugin marketplace update illustration-picker`, then `/reload-plugins`. Updates are not automatic for a marketplace you added yourself: turn them on in `/plugin`, Marketplaces tab. To stay on a version, add the marketplace with its tag: `/plugin marketplace add MontaineMarteau/illustration-picker#v1.0.0`.

### Other agents (Agent Skills format)

The folder `skills/illustration-picker` follows the [Agent Skills](https://agentskills.io) format. Copy it into the skills folder of your agent, and copy it again to update:

| Agent | Folder for you | Folder for one project | Tested |
|---|---|---|---|
| OpenAI Codex | `~/.agents/skills/` | `.agents/skills/` | yes |
| GitHub Copilot | `~/.copilot/skills/` | `.github/skills/` | no |
| Cursor | | `.cursor/skills/` | no |

Codex runs commands in a sandbox that has no network access by default, and the scripts need it to reach the image sources. Approve the command when Codex asks; `network_access = true` in `~/.codex/config.toml` (`[sandbox_workspace_write]`) also works, but opens the network to every command of every session.

### Requirements

- **Python 3.10 or later**. The search, the board and the credits need no extra package. Check with `python3 --version` (Mac, Linux) or `py -3 --version` (Windows). To install it: [python.org](https://www.python.org/downloads/), or `winget install Python.Python.3.13` on Windows, or `brew install python` on a Mac. On a Mac with Python from python.org, run once *Install Certificates.command* from the Python folder in Applications.
- **Optional, crop and colours**: `pip install -U pillow` (10.3 or later). Without it the board hides them.
- **Optional, your real slides**: PowerPoint on Windows, and `pip install -U pillow python-pptx pywin32`. A copy of the deck is exported; yours is never opened.
### Keys (optional)

Five sources need no key: web pages, Wikimedia Commons, Openverse, the museums and xkcd. Two need your own key, free:

- **Unsplash**, for photos: create an account, then an application on [unsplash.com/oauth/applications](https://unsplash.com/oauth/applications), and copy its *Access Key*.
- **Pixabay**, mostly for drawings: create an account, then copy the key shown on [pixabay.com/api/docs](https://pixabay.com/api/docs/).

Write them in a file named `.illustration-picker.json` in your home folder (`C:\Users\<you>` on Windows, `/Users/<you>` on a Mac):

```json
{"keys": {"unsplash": "your Access Key", "pixabay": "your key"}}
```

On a Mac or Linux, `chmod 600 ~/.illustration-picker.json` keeps the file to you. Never paste a key into the conversation with your agent. The environment variables `UNSPLASH_ACCESS_KEY` and `PIXABAY_API_KEY` work too. `python find_candidates.py --sources` says which sources are open.

### Settings

None is needed. To use your own colours, or always the same language, write `~/.illustration-picker.json`:

```json
{"lang": "en", "colours": {"brand": "#007F9E"}}
```

Your colours replace the four offered by default. The file named by the variable `ILLUSTRATION_PICKER_SETTINGS` is read over it: a project can have its own settings, and keep your keys. In a folder synchronised with a cloud, `"candidates": "D:/cache/candidates"` keeps the candidates and the board out of it: only the images you keep are written in your project. The other settings are listed at the top of `scripts/settings.py`; a file that cannot be used stops the scripts and says why.

### Proxy

On a company or hospital network where only the proxy knows outside addresses, the built-in sources work as they are. Web pages and Openverse images need `"trust_proxy": true` in the settings file: a name your computer cannot check then goes to the proxy, and the proxy's rules decide what can be reached, the company's own machines included.

## Licences of the images

| Badge | Licences | What it allows |
|---|---|---|
| free to use | public domain, CC0, Unsplash and Pixabay licences | any use, credit welcome |
| credit required | CC BY, CC BY-SA | any use, with the credit line |
| non-commercial | CC BY-NC, xkcd | never in a paid deliverable |
| rights to check | images taken from web pages | ask the rights holder, or use only where the law allows (teaching, quotation) |

Images from web pages are the most useful for a notion with a template or a gesture (a canvas, a workshop format), and they are copyrighted. The tool says so for each of them; the decision is yours.

## What leaves your computer

The search words go to the sources you use, and the images are downloaded from them: `commons.wikimedia.org`, `upload.wikimedia.org`, `thumb.wikimedia.org`, `api.openverse.org` and the image hosts it points to (such as `live.staticflickr.com`), `collectionapi.metmuseum.org`, `images.metmuseum.org`, `api.artic.edu`, `www.artic.edu`, `www.explainxkcd.com`, `xkcd.com`, `imgs.xkcd.com`, `api.unsplash.com`, `images.unsplash.com`, `pixabay.com`, the web pages given to the search, and the hosts their images point to (redirections included); only addresses on the internet are opened, never your computer nor your local network. Behind a proxy, the proxy has the last word on the address. Nothing else: no account, no statistics. The plugin has no hook and no server; it runs three Python scripts when the agent calls them.

## Files

```
<folder>/
  slide-3.jpg            the image kept for the slot "slide-3"
  credits.json           credit line, licence, usage, origin of each image kept
  SOURCES.md             the same, as a table
  _candidates/           every candidate and the board; can be deleted once you are done
```

## Limits

Version 2.2.0, December 2026, shared as it is. The scripts depend on public APIs that change: two of them changed between October and December 2026. If a source stops answering, the others go on, and `python find_candidates.py --sources` says which sources are open.

## Use from Python

A program that wraps the scripts (its own commands, its own names on disk) calls them as a library. These names are supported and follow the version number:

- `settings.configure(files, **values)`: the settings of the process; `"format"` gives other names on disk, `"options"` other names to the options quoted in the messages, `"text"` other words on the board, `"generic_folders"` more folder names that do not name a board.
- `sources.SOURCES`, `sources.from_pages()`, `from_commons()`, `from_museums()`, `from_openverse()`, `from_xkcd()`, `from_unsplash()`, `from_pixabay()`, `sources.sources_status()`: the searches.
- `find_candidates.gather(dest, slot, candidates, what, concept, keep)`: download and record.
- `build_board.build(dest, title, deck=, content=, anew=)`, `slides.prepare(dest, deck, notes, redo, exporter)`: the board, with slides exported by PowerPoint or by your own `exporter(copy, folder)`.
- `summary.parse(text)`, `keep_choices.record_summary(dest, text)`, `keep_choices.record_choices(dest, pairs, header, redo)`, `keep_choices.notify_unsplash(candidate, name)`: the record.
- `net.fetch()`, `net.fetch_with_headers()`: a download with the checks of the tool, for a source of your own.

## Contributing

`python -m unittest discover -s tests` runs the tests; the page needs `pip install playwright "pillow>=10.3" python-pptx` and `playwright install chromium`, and is skipped without them; `NETWORK=1` adds the real calls to the sources. `ruff check .` and `ruff format --check .` (ruff 0.17.8, settings in `pyproject.toml`) must pass: the CI runs both, the tests on Windows, macOS and Linux with Python 3.10 and 3.13, and the page in Chromium.

## Licence

Code under the MIT licence. Montaine Marteau, 2026.
