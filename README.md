# illustration-picker

[Français](README.fr.md)

A skill for Claude Code and other coding agents that finds illustrations for a slide, a document section or a web page, lets you choose them on a board in your browser, and keeps the credit and licence of each image you keep.

![The choice board](docs/board.png)

*Thumbnails: Wikimedia Commons and Metropolitan Museum of Art, author and licence under each card.*

## How it works

1. **You ask your agent**: "Find an illustration for my slide on survivorship bias." The agent writes one sentence per slot on what the image must show, and plans two or three concepts.
2. **The agent searches** Wikimedia Commons, Openverse (Creative Commons images from Flickr, iNaturalist and others), the Metropolitan Museum and the Art Institute of Chicago, xkcd, Unsplash, and the web pages its own search found. Logos, thumbnails, banners and duplicates are dropped.
3. **You choose on the board.** Every candidate shows its source, author, size and a usage badge: free to use, credit required, non-commercial, rights to check. The agent marks the ones it recommends; it never hides the others. For each slot you keep an image, ask for another search, give an idea to search, or decide there is no image. You paste the summary back into the conversation.
4. **The agent records your choice**: each image is copied as `<folder>/<slot>.<ext>`, with its credit line in `credits.json` and a line in `SOURCES.md`. It warns you about every image whose licence restricts its use.

The board and the messages are in English or French, after your browser and system language.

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

### Other agents (Agent Skills format)

The folder `skills/illustration-picker` follows the [Agent Skills](https://agentskills.io) format. Copy it into the skills folder of your agent:

| Agent | Folder for you | Folder for one project | Tested |
|---|---|---|---|
| OpenAI Codex | `~/.agents/skills/` | `.agents/skills/` | yes |
| GitHub Copilot | `~/.copilot/skills/` | `.github/skills/` | no |
| Cursor | | `.cursor/skills/` | no |

Codex runs commands in a sandbox that has no network access by default, and the scripts need it to reach the image sources. Allow it in `~/.codex/config.toml` (`[sandbox_workspace_write]`, `network_access = true`), or approve the command when Codex asks.

### Requirements

- **Python 3.10 or later**, with no extra package. Check with `python3 --version` (Mac, Linux) or `py -3 --version` (Windows). To install it: [python.org](https://www.python.org/downloads/), or `winget install Python.Python.3.12` on Windows, or `brew install python` on a Mac. On a Mac with Python from python.org, run once *Install Certificates.command* from the Python folder in Applications.
- **Optional, Unsplash photos**: an Access Key from [unsplash.com/developers](https://unsplash.com/developers) (create an app, copy the Access Key), in the `UNSPLASH_ACCESS_KEY` environment variable. Every other source works without a key.

## Licences of the images

| Badge | Licences | What it allows |
|---|---|---|
| free to use | public domain, CC0, Unsplash License | any use, credit welcome |
| credit required | CC BY, CC BY-SA | any use, with the credit line |
| non-commercial | CC BY-NC, xkcd | never in a paid deliverable |
| rights to check | images taken from web pages | ask the rights holder, or use only where the law allows (teaching, quotation) |

Images from web pages are the most useful for a notion with a template or a gesture (a canvas, a workshop format), and they are copyrighted. The tool says so for each of them; the decision is yours.

## What leaves your computer

The search words go to the sources you use, and the images are downloaded from them: `commons.wikimedia.org`, `upload.wikimedia.org`, `api.openverse.org` and the image hosts it points to (such as `live.staticflickr.com`), `collectionapi.metmuseum.org`, `images.metmuseum.org`, `api.artic.edu`, `www.artic.edu`, `www.explainxkcd.com`, `xkcd.com`, `imgs.xkcd.com`, `api.unsplash.com`, `images.unsplash.com`, and the web pages given to the search. Nothing else: no account, no statistics. The plugin has no hook and no server; it runs three Python scripts when the agent calls them.

## Files

```
<folder>/
  slide-3.jpg            the image kept for the slot "slide-3"
  credits.json           credit line, licence, usage, origin of each image kept
  SOURCES.md             the same, as a table
  _candidates/           every candidate and the board; can be deleted once you are done
```

## Limits

This is the December 2026 version, shared as it is. The scripts depend on public APIs that change: two of them changed between October and December 2026. If a source stops answering, the others go on, and `python find_candidates.py --sources` says which sources are open.

Tests: `python -m unittest discover -s tests`, and `NETWORK=1 python -m unittest discover -s tests` for the real calls.

## Licence

Code under the MIT licence. Montaine Marteau, 2026.
