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
  { from: "video", to: "a GIF", id: "video_to_animation" },
  { from: "voice note", to: "a transcript", id: "audio_to_text" },
  { from: "photo", to: "a spoken story", id: "image_to_audio" },
  { from: "script", to: "a narrated video", id: "text_to_video" },
  { from: "song", to: "a visualiser", id: "audio_to_video" },
  { from: "GIF", to: "a contact sheet", id: "animation_to_image" },
  { from: "idea", to: "a poster", id: "text_to_image" },
  { from: "lecture", to: "notes", id: "video_to_text" },
];

export const pairId = (from: MediaFormat, to: MediaFormat) => `${from}_to_${to}`;
export const pairOf = (id: string) => id.split("_to_") as [MediaFormat, MediaFormat];
