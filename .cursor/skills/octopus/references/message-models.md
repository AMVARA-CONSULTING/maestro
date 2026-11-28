# Message models (drafts only)

Templates for structure. Fill only with recorded facts. Adapt per contact.
Never treat a draft as sent until Luipy confirms.

**When to draft at all:** only if Luipy asked to prepare or send a mail
(first pitch, welcome, or an explicit reply/ack). Inbox review and
“registré respuesta” alone do **not** authorize a reply draft.

**Delivery:** post drafts in **Discord** (or thread outbound `.txt`). Never
create Roundcube/IMAP Drafts as staging. Send only via **MMS** after Luipy
returns an edited final and explicitly asks to send.

## Developer — first contact (like / match / interest)

Subject ideas (pick one concrete):

- Helio-3 The Lab — thanks for the Mad Octopus match
- Helio-3 The Lab — possible Steam bundle after launch

Body pattern:

```
Hi <name or team>,

I'm Luipy, developer of Helio-3 The Lab.
Thanks for the <like | match | interest> on <origin>.

Helio-3 is not published yet and I do not have a confirmed release date.
I plan to ship soon, but I prefer not to promise a date.

I would like to explore a Steam bundle (or joining an existing one) after
Helio-3 is out — or another collaboration if that fits better. If our dates
do not align, we can reconnect later without pressure.

Steam: https://store.steampowered.com/app/5459740/
Web: https://helio3.ldeluipy.es/

Happy to continue here by email or on Discord (luipy56).

Best,
Luipy

Have a nice day!
```

(Always keep the final `Have a nice day!` line unless Luipy omits it.)

Do **not** add Mad Octopus match board URLs (`madoctopus.fun/…`) in the body.
Name the match in plain text; store the link in the agenda only.

Do **not** use the em dash character `—` anywhere in the draft.

## Developer — already published peer

Emphasize reconnect **after** Helio-3 ships. Do not imply their current
storefront campaign must wait for us.

## Developer — they have a fixed launch date

Acknowledge their date without promising Helio-3 will match it. Offer to talk
again when Helio-3 is live.

## Press / creator — first pitch

Write the body in the contact `mail_lang` (`en` / `es` / `ca`). If unset or
`ask`, ask Luipy first. Subject example below is English; localize the
subject too when `mail_lang` is not `en`.

Subject: `Helio-3 The Lab - <specific angle>` (+ `Steam key included` only if
an authorized key is actually attached). No em dash in subject or body.

Body pattern (English shape; translate when `mail_lang` is `es` / `ca`):

```
Hi <name>,

I'm Luipy, indie developer of Helio-3 The Lab: an incremental lab game
about nuclear physics, fusion/fission, and prestige loops.

I am writing because <verified reason tied to their channel>.

Ask for a video / coverage **about** Helio-3 (review, Shorts, discovery
mention). Do **not** frame the ask as “come play it” / “try the Demo for fun”
as the main CTA. The Demo can stay as a fact + link; the ask is coverage.

The free Demo is live on Steam. The full game is still coming soon.

Steam: https://store.steampowered.com/app/5459740/Helio3_The_Lab/
Trailer: https://youtu.be/hjqMR_gdCMQ
Press kit: https://helio3.ldeluipy.es/presskit/

Thanks for your time.
Luipy

Have a nice day!
```

Always include Steam + trailer + press kit (Luipy 2026-11-15). Do **not** add
a separate Demo app URL; the main Steam page already shows Demo download.
Strip YouTube `?si=` tracking params. Attach an authorized key in-mail when
the creator expects keys up front; otherwise omit or use a soft offer only if
Luipy wants that tone.

## After Luipy confirms send

1. Set status to `contactado` (or keep `en_conversacion` if already talking).
2. Fill `last_outbound` with summary + source (`confirmación del usuario`).
3. Leave send date empty if unknown; never invent one.
4. Append history entry.
