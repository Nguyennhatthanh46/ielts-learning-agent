---
name: reading-item-generation
description: Generate and verify original Academic Reading and Listening exercises for UC-04.
---

# Reading and Listening Item Generation

Use this skill when a learner requests a new exercise or the project prepares an original bank seed. The runtime entry point is `ielts_agent.practice_generation.generate_practice`.

## Input and output

Accept `skill` (`reading` or `listening`), an approved `topic` (`environment`, `urban_transport`, or `study_work`), and a `target_band` from 0 to 9 in half-band increments.

Produce an original English title and text, with 8–13 questions covering True/False/Not Given, Multiple Choice and Sentence Completion. Each question has an ID, prompt and one answer. Use four options for Reading Multiple Choice and three for Listening. In each Multiple Choice and Completion group, order questions by where their answers occur. Completion has one blank written as `___` with a one- or two-word limit. Copy the answer exactly from the text. A hyphenated word counts as one word. Use a verbatim quote for each answer and a null quote for Not Given.

## Procedure

1. Validate input. Ask the generator for a 600–900 word Reading passage or a 400–700 word Listening script. Use original material and the official IELTS format as a reference for question structure. Use a monologue or a dialogue with two speakers for Listening. Label each dialogue turn with its speaker. Treat Listening True/False/Not Given as supplementary practice.
2. Check the draft with code. Validate shape, counts, options, answer type, completion word limits, evidence and order. Resolve each quote to its first exact occurrence using Unicode code-point offsets.
3. Send only the text and remaining public questions to the independent solver. Reject any missing, uncertain, disagreeing or unsupported answer. Record both checks by question ID.
4. Retry the whole item if more than 20% of the original questions were removed, fewer than eight remain, any required kind is absent, or the text duplicates a bank item for the same skill. Allow the initial attempt plus two retries, each with at most one generator call and one solver call. End immediately on provider failure.

## Example

For `{"skill":"listening","topic":"study_work","target_band":6.0}`, a script might describe a training session. If it contains “Bring your student card to the front desk”, the prompt “Bring your ___ to the front desk” can use `max_words: 2`, answer `student card` and that verbatim quote.

## Final check

Save only an item that passed both layers, with source, license, author, creation time, model IDs, prompt version and verification trace. Hash the full text after NFC and newline normalization to enforce same-skill uniqueness. For Listening on the Web, render the verified script as audio before publishing a new exercise. Release the transcript with the submitted result, alongside the answer key and evidence.
