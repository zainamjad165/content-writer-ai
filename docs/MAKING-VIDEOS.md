# Making videos

The app turns a finished script into a vertical 720 x 1280 MP4 for Reels, Shorts and TikTok. It uses uploaded product pictures when provided, or text cards when no pictures are available.

## What goes into a video

| Part | Where it comes from |
|---|---|
| Video assembly | ffmpeg and Pillow |
| Pictures | Your uploads, or text cards |
| Voiceover | Microsoft's Edge voices through `edge-tts` (English, optional) |
| On-screen text and captions | Drawn by the app with bundled fonts |

A shot list uses its timestamps, on-screen text and voiceover. A plain voiceover script is split into sentences and shown as captions. With voiceover, each sentence stays on screen as long as it is spoken plus a short pause. Without voiceover, the sentences are spread over the selected video length.

## Pictures and text cards

- Upload up to six product pictures to use them throughout the video.
- Choose **What the video will show** to use an uploaded picture or a text card for each part.
- If you do not upload pictures, the app creates clean text cards using your product name.

## Using it

1. Write a script as usual.
2. Open **Make a video from this script**, choose the version, and optionally upload product pictures.
3. Choose a voice, speed and captions. Press **Preview this voice** to hear a sample, then review the plan and press **Make the video**.
4. Watch the video and download the MP4. You are responsible for having the right to use any pictures you upload.

## Things to know

- **Voiceover is optional.** `edge-tts` uses the voice service built into Microsoft Edge. It needs no account, but it is unofficial and its terms for commercial use are unclear. If it fails, the video is made with captions only. For work you sell, consider recording your own voiceover.
- **Music is not included.** Add music in your editing app, using music you have the right to use.
- **Limits:** 5 videos per visit, at most 6 pictures (10 MB each), 14 parts and 90 seconds.
- **Privacy:** Uploaded pictures are used only while the video is being made, then deleted. They are never sent to the developer's Discord channel.

## If something goes wrong

| What you see | What it means |
|---|---|
| "No voiceover: The free voice service could not be reached or has changed." | Microsoft's voice service did not answer. Try again later, or use captions only. |
| "Making the video took too long." | Use a shorter script or fewer parts. |
