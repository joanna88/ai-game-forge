# Security

This document describes the assumptions behind the application, the protections built on them and their known limits. The application has not been audited by an independent party.

## Assumptions

The application was designed as a local tool: for one person, on one computer, without exposure to the internet. The protections follow from that assumption.

- **What is protected:** the user's files, the computer's resources and the credibility of results.
- **What is treated as untrusted:** model responses, model files, other pages open in the browser, imported files and all input data.
- **What is out of scope:** a malicious program already running under the user's account. Such a program has the same rights as the application, so it cannot be stopped from inside it.

Making the application available on a network or to several people would need additional protections that are not included here.

## The most important rule

A model returns **text only**. The program looks in it for one action from the list of legal moves. There is no path by which model text could run code or a system command, read a file or send a network request.

## Threats and protections

| Threat | Protection |
|---|---|
| Access from the network | Listening on `127.0.0.1` only |
| A foreign page sends requests to the application | Session, `Origin` and `Host` checks, strict CORS |
| Unauthorised WebSocket | Same session, `Origin` and `Host` checks, at most 10 viewers; a viewer who sends anything is disconnected |
| Invalid or huge data | Pydantic validation, request size limit |
| Escaping a directory (path traversal) | The API takes identifiers, not paths; the result must lie in an allowed directory, also after resolving links |
| Malicious model file | Only `safetensors`, GGUF and known text files, no pickle, `trust_remote_code` always off |
| Model substitution | Consent and download refer to one exact Hugging Face revision; checksums are verified |
| Filling the disk | Downloads: size preview, consent, free space check. Results: nothing new is stored when less than 200 MB is left |
| Requests to arbitrary addresses (SSRF) | Provider address only in `.env`, and only on the local computer; proxy settings are ignored |
| Data sent to the cloud without the user knowing | Cloud off by default and clearly marked |
| Unplanned cloud costs | Spending limit checked before every question; estimate before an experiment |
| Malicious results package | Import only from the terminal; 250 MB limit, validation, every game replayed and compared with its recorded result, moves and reward; unknown games and agents, unlikely numbers and dates refused; control characters removed from text; contents never executed |
| Hung model | Time and token limits, cancellation; an experiment ends after 5 decisions in a row without an answer |
| Endless game | Move limit in every game |
| Overload | At most 100,000 games in a series and 50 experiments in the queue, one model at a time |
| Hidden information leaking to a player | In Treasure Hunt a person who plays gets only what the agent would see; the full board appears after the game |
| Prompt injection | Allow-list of actions; earlier model words never return to the prompt; limits and cleaning of stored lessons |
| Mixing of experiments | Separate copy of the strategy and separate seeds |
| XSS through model text | Shown as plain text only, CSP policy |
| Other users of the same computer | New files and the database are readable only by the user who started the application |
| Leaking secrets | `.env` outside git, values hidden in logs |
| Vulnerable libraries | Lock files; `make audit` compares them with public lists of known vulnerabilities |

A model call has to stop by itself when its time runs out, because a waiting thread cannot be killed from outside. Tests check this for every provider.

## Downloading models

1. The application shows the files, their total size and the licence. Nothing is downloaded yet.
2. The user confirms. The confirmation contains the revision and size, so a repository changed in the meantime is refused.
3. Free disk space is checked, with 2 GB kept in reserve.
4. Files go to a temporary directory. Their size and checksum are compared with those given by Hugging Face.
5. Only a complete model appears on the list. After an error or cancellation the partial files are removed.

The Hugging Face token is sent only to Hugging Face, not to the servers it redirects to. **Limitation:** a matching checksum proves that the file is the one published, not that its author is trustworthy.

## Cloud spending limit

Before a question the application reserves its highest possible cost. If that does not fit in the limit, the question is not sent. After a timeout the reservation stays, because the question may have been billed.

**Limitation:** the limit counts from the start of the application and relies on the price list from Hugging Face. Setting a limit on the Hugging Face account as well is recommended.

## Results from another computer

Replaying proves that the games in a package are possible under the rules. **Limitation:** it does not prove who played them: times, tokens and justifications could be made up. Only files from a trusted source should be imported.

## Docker

- The port is published on `127.0.0.1` only. Inside the container the server listens on all addresses, because Docker requires it. The sign-in token is still needed.
- The process runs without administrator rights, with a read-only file system except for the data volume, and with memory and process limits.
- `.dockerignore` lets only listed files into the image, so `.env` and local data stay out.

**Limitations:** the sign-in link is visible in `docker compose logs` until the container is removed; it stops working after a restart. Values from `.env` are visible to anyone who can run `docker inspect` on the local computer.

## Signing in

1. On startup the backend creates a random token and prints `http://127.0.0.1:PORT/#token=...` in the terminal.
2. The part after `#` is not sent to the server as part of the address, so it does not reach request logs.
3. The page exchanges the token for an `HttpOnly`, `SameSite=Strict` session cookie and removes it from the address bar.
4. Requests that change data must carry a matching `Origin` header. `SameSite` alone is not enough, because other applications on `localhost` count as the same site.

**Limitation:** browsers do not separate cookies by port. Another local application opened at the same address may receive the cookie, so sessions expire when the backend restarts. Its pages cannot read the responses of AI Game Forge in the browser, but the application itself could use the cookie.

## Prompt injection

Text can always influence a model's answer, and this cannot be fully prevented. The design limits the consequences instead: at worst the agent makes a weak but legal move. Lessons stored by an agent are treated as untrusted: at most 8, each a single line of up to 160 characters, in a separate place in the prompt. The same is checked when a strategy is loaded or imported.

## Privacy

- The application sends no usage statistics.
- It connects to the internet only at the user's request: when downloading a model or after a cloud model is turned on. In the latter case the game state and prompts go to an external company.
- The Hugging Face token is optional and kept only in `.env`.
- The interface shows the short justification given by the model. It is not a record of its internal reasoning, and this is stated next to it.
