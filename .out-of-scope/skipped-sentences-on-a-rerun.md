# Leaving skipped sentences out when a rerun reuses a chapter

The audio job does not take a chapter as it is when one of its sentences could not be spoken
by the voice in the earlier run. It tries that sentence again and makes the chapter again.

## Why this is out of scope

When a run resumes, replaces an audiobook or adds chapters, the audio job compares each
recorded chapter with what it would make now. A sentence the voice could not speak is in no
cache, so the chapter does not match and is made again: the voice tries that one sentence
again, everything else comes from the chunk cache, and the chapter is encoded again.

The finished check behind `convert --with-script` does leave such sentences out (#1252),
because it would otherwise refuse every audiobook with one. It can, since a finished run
writes the list of skipped sentences. An unfinished run has no such list.

Doing the same in the audio job would need that list kept for an unfinished run too: a new
field in the chapter record, which is a format change to files on people's disks. The gain is
one chapter's encoding time per rerun, for books that have such a sentence. And a rerun
trying a failed sentence again is what a person who runs the job again would expect.

So the two checks differ on purpose: the finished check asks "is this what the run would end
with", the audio job asks "is there anything left to try".

## Prior requests

- #1523: "app: a chapter with a sentence the voice could not speak is spoken and encoded again on every rerun"
