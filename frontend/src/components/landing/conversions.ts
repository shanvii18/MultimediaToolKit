import { MediaFormat } from "@/types";

export const FORMATS: MediaFormat[] = ["text", "image", "audio", "video", "animation"];

/** Short, honest names for each of the 20 directed conversions (labels match the backend registry's modes). */
export const PAIR_LABELS: Record<string, string> = {
  text_to_image: "Poster · AI image",
  text_to_audio: "Speech",
  text_to_video: "Narrated scenes",
  text_to_animation: "Kinetic type",
  image_to_text: "OCR · describe",
  image_to_audio: "Read aloud",
  image_to_video: "Camera motion",
  image_to_animation: "Motion loop",
  audio_to_text: "Transcript",
  audio_to_image: "Waveform · spectrogram",
  audio_to_video: "Visualiser",
  audio_to_animation: "Waveform loop",
  video_to_text: "Transcript",
  video_to_image: "Best frame · poster",
  video_to_audio: "Extract audio",
  video_to_animation: "Clip to GIF",
  animation_to_text: "Read on-screen text",
  animation_to_image: "Contact sheet",
  animation_to_audio: "Narrate visuals",
  animation_to_video: "GIF to MP4",
};

/** Headline examples for the hero: "Turn your {from} into {to}." */
export const HERO_EXAMPLES: { from: string; to: string; id: string }[] = [
  { from: "video", to: "a gif", id: "video_to_animation" },
  { from: "voice note", to: "a transcript", id: "audio_to_text" },
  { from: "photo", to: "a voice", id: "image_to_audio" },
  { from: "script", to: "a film", id: "text_to_video" },
  { from: "song", to: "a visualiser", id: "audio_to_video" },
  { from: "gif", to: "a poster", id: "animation_to_image" },
  { from: "idea", to: "an image", id: "text_to_image" },
  { from: "lecture", to: "notes", id: "video_to_text" },
];

export const pairId = (from: MediaFormat, to: MediaFormat) => `${from}_to_${to}`;
export const pairOf = (id: string) => id.split("_to_") as [MediaFormat, MediaFormat];

/** The tasks most visitors come for, in plain words (shown first on Home and Convert). */
export const POPULAR_TASKS: { id: string; label: string; hint: string }[] = [
  { id: "video_to_audio", label: "Video to MP3", hint: "Keep just the sound of a video" },
  { id: "image_to_text", label: "Photo to text", hint: "Copy the words out of a picture" },
  { id: "video_to_text", label: "Video to subtitles", hint: "Get SRT/VTT subtitles and a transcript" },
  { id: "text_to_audio", label: "Text to speech", hint: "Hear your text read aloud" },
  { id: "video_to_animation", label: "Video to GIF", hint: "Turn a clip into a GIF" },
];

/** Everyday words people search for, so "mp3" or "subtitles" finds the right tool. */
export const SEARCH_WORDS: Record<string, string> = {
  text_to_image: "poster picture photo image ai art generate",
  text_to_audio: "speech voice read aloud tts mp3 narration",
  text_to_video: "video slides story narrated scenes",
  text_to_animation: "gif animation kinetic typography",
  image_to_text: "ocr photo picture scan text copy words describe",
  image_to_audio: "read aloud speech voice describe photo",
  image_to_video: "slideshow motion zoom photo video",
  image_to_animation: "gif loop motion photo",
  audio_to_text: "transcribe transcript speech to text voice note lecture",
  audio_to_image: "waveform spectrogram cover art",
  audio_to_video: "visualizer visualiser music video waveform",
  audio_to_animation: "gif waveform loop",
  video_to_text: "subtitles captions srt vtt transcript transcribe",
  video_to_image: "thumbnail frame screenshot poster still",
  video_to_audio: "mp3 extract audio sound music wav",
  video_to_animation: "gif clip meme",
  animation_to_text: "gif ocr text words read",
  animation_to_image: "gif frame contact sheet poster",
  animation_to_audio: "gif speech narrate soundtrack",
  animation_to_video: "gif to mp4 video convert",
};
