# The story formula: four beats, one twist

A Short that gets shared is a story with an ending, not a fact. "Why lighthouses have stripes" is a fact.
"The man who wished for the storm" is a story. Same look, same tools; only the story changed.

| Beat | Job | Example (Eddystone, 1703) |
|---|---|---|
| Claim | Who did what, when. A year or number helps. | In 1698, a man built a lighthouse on a rock in the open sea. |
| Doubt | Someone says it can't be done or won't last. | People said it would never survive. |
| Boast | The stakes go up, ideally in the person's own words. | He said he wished he could be inside it, during the greatest storm there ever was. |
| Twist | What happened. The last line as short as possible. | In 1703, the greatest storm came. He was inside. By morning, the lighthouse was gone. So was he. |

Rules
- 40 to 65 words in total (about 15 to 22 seconds of voice).
- Every line can be one picture. If you can't picture it, rewrite it.
- The last line is 5 words or fewer. "So was he." is three.
- True, and checked in two independent sources. Note any date the sources disagree on.
- Find the twist first, then write backwards to the claim.

`story.json` shape:

    {"title": "The man who wished for the storm",
     "lines": [
       {"beat": "claim", "text": "In 1698, a man built a lighthouse on a rock in the open sea."},
       {"beat": "doubt", "text": "People said it would never survive."},
       {"beat": "boast", "text": "He said he wished he could be inside it, during the greatest storm there ever was."},
       {"beat": "twist", "text": "In 1703, the greatest storm came."},
       {"beat": "twist", "text": "He was inside."},
       {"beat": "twist", "text": "By morning, the lighthouse was gone."},
       {"beat": "twist", "text": "So was he."}],
     "sources": ["https://en.wikipedia.org/wiki/Henry_Winstanley", "https://..."]}
