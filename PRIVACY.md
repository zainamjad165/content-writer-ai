# Privacy, in plain words

**Who runs this tool.** The developer of Content Writer AI. For questions or deletion
requests, open an issue on this project's GitHub repository.

**What it handles.** What you type into the form (product, audience, benefits, offer, call
to action and so on), the copy the AI writes, and, if you save one, your review. If you
provide a product or landing page URL, the app fetches that public webpage and extracts
visible text such as its title, description, headings, product details and stated prices or
offers to help build the brief.

**Where it goes.**

- **Google Gemini.** Your brief is sent to Google to generate the copy. The tool uses the
  free tier, and on the free tier Google may use what is sent to improve its products. Any
  extracted page text is included with the brief sent to Gemini. The URL and extracted page
  text are not included in the developer log or history CSV.
- **If you make a video.** The voiceover words go to Microsoft's free text-to-speech
  service. Pictures you upload stay on the server only while the video is rendered, then
  they are deleted.
- **Hosting.** Streamlit Community Cloud.
- **Developer log (opt in).** A copy of your brief and result is sent to a private channel
  the developer uses to fix problems ONLY if you tick the box under Privacy. It is off by
  default, never resold, never published. If you do not opt in, nothing is sent to the
  developer's channel.
- **History CSV (opt in at download).** If you check the option beside the history download,
  the data from that CSV is sent to the configured Discord webhook as separate, formatted
  messages (one per result) when you download it. It includes product details and generated
  text from your current visit. This option is off by default.

**What we don't do.** We don't sell your data and there are no accounts. Generated work
stays in your current app session unless you choose to save a review.

**Please don't enter** confidential client information, passwords or other people's
personal data. Use general or made-up details if in doubt.

**Retention and deletion.** Messages in the developer's private channel are kept up to
90 days, then deleted. Email or open an issue to request deletion of anything you sent.

**Children.** This tool is not meant for children.

**Changes.** This page is updated when the policy changes. Last updated: 12 December 2026.

*This is a plain-language summary, not legal advice. Before promoting this tool publicly,
have a lawyer confirm it matches the law where your users live.*