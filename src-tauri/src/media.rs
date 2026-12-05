//! Music that's playing in Windows (GSMTC: Global System Media Transport Controls).
//!
//! Works with any app that publishes its session to Windows: Spotify, the
//! browser (YouTube, KokoMusic web), the media player, etc.

use serde::Serialize;

#[derive(Serialize, Default, Clone)]
pub struct NowPlaying {
    pub title: String,
    pub artist: String,
    pub album: String,
    pub source: String,
    pub playing: bool,
    pub position: f64,
    pub duration: f64,
    /// Cover as a data URL (base64 PNG/JPEG), or empty.
    pub cover: String,
}

#[cfg(windows)]
mod imp {
    use super::NowPlaying;
    use windows::Media::Control::{
        GlobalSystemMediaTransportControlsSessionManager as Manager,
        GlobalSystemMediaTransportControlsSessionPlaybackStatus as Status,
    };
    use windows::Storage::Streams::{DataReader, InputStreamOptions};

    fn ticks_to_secs(t: i64) -> f64 {
        t as f64 / 10_000_000.0
    }

    pub fn now_playing(with_cover: bool) -> windows::core::Result<Option<NowPlaying>> {
        let mgr = Manager::RequestAsync()?.get()?;
        let session = match mgr.GetCurrentSession() {
            Ok(s) => s,
            Err(_) => return Ok(None),
        };
        let props = session.TryGetMediaPropertiesAsync()?.get()?;
        let info = session.GetPlaybackInfo()?;
        let timeline = session.GetTimelineProperties()?;
        let title = props.Title()?.to_string();
        if title.is_empty() {
            return Ok(None);
        }
        let mut np = NowPlaying {
            title,
            artist: props.Artist()?.to_string(),
            album: props.AlbumTitle()?.to_string(),
            source: session.SourceAppUserModelId()?.to_string(),
            playing: info.PlaybackStatus()? == Status::Playing,
            position: ticks_to_secs(timeline.Position()?.Duration),
            duration: ticks_to_secs(timeline.EndTime()?.Duration - timeline.StartTime()?.Duration),
            cover: String::new(),
        };
        if with_cover {
            if let Ok(thumb) = props.Thumbnail() {
                if let Ok(stream) = thumb.OpenReadAsync().and_then(|op| op.get()) {
                    let size = stream.Size().unwrap_or(0) as u32;
                    if size > 0 && size < 4_000_000 {
                        let reader = DataReader::CreateDataReader(&stream)?;
                        reader.SetInputStreamOptions(InputStreamOptions::ReadAhead)?;
                        reader.LoadAsync(size)?.get()?;
                        let mut buf = vec![0u8; size as usize];
                        reader.ReadBytes(&mut buf)?;
                        let mime = stream.ContentType().map(|s| s.to_string()).unwrap_or_default();
                        let mime = if mime.is_empty() { "image/png".to_string() } else { mime };
                        use base64::Engine;
                        np.cover = format!("data:{mime};base64,{}", base64::engine::general_purpose::STANDARD.encode(buf));
                    }
                }
            }
        }
        Ok(Some(np))
    }

    pub fn control(action: &str, seek_secs: Option<f64>) -> windows::core::Result<bool> {
        let mgr = Manager::RequestAsync()?.get()?;
        let session = match mgr.GetCurrentSession() {
            Ok(s) => s,
            Err(_) => return Ok(false),
        };
        let op = match action {
            "toggle" => session.TryTogglePlayPauseAsync()?,
            "play" => session.TryPlayAsync()?,
            "pause" => session.TryPauseAsync()?,
            "next" => session.TrySkipNextAsync()?,
            "prev" => session.TrySkipPreviousAsync()?,
            "seek" => session.TryChangePlaybackPositionAsync((seek_secs.unwrap_or(0.0) * 10_000_000.0) as i64)?,
            _ => return Ok(false),
        };
        op.get()
    }
}

/// Master volume of the default output device (0..1), via Core Audio.
#[cfg(windows)]
mod volume {
    use windows::Win32::Media::Audio::Endpoints::IAudioEndpointVolume;
    use windows::Win32::Media::Audio::{eMultimedia, eRender, IMMDeviceEnumerator, MMDeviceEnumerator};
    use windows::Win32::System::Com::{CoCreateInstance, CoInitializeEx, CLSCTX_ALL, COINIT_MULTITHREADED};

    fn endpoint() -> windows::core::Result<IAudioEndpointVolume> {
        unsafe {
            let _ = CoInitializeEx(None, COINIT_MULTITHREADED);
            let en: IMMDeviceEnumerator = CoCreateInstance(&MMDeviceEnumerator, None, CLSCTX_ALL)?;
            let dev = en.GetDefaultAudioEndpoint(eRender, eMultimedia)?;
            dev.Activate::<IAudioEndpointVolume>(CLSCTX_ALL, None)
        }
    }
    pub fn get() -> windows::core::Result<f32> {
        unsafe { endpoint()?.GetMasterVolumeLevelScalar() }
    }
    pub fn set(v: f32) -> windows::core::Result<()> {
        unsafe { endpoint()?.SetMasterVolumeLevelScalar(v.clamp(0.0, 1.0), std::ptr::null()) }
    }
}

#[tauri::command]
pub async fn media_volume(set: Option<f32>) -> Option<f32> {
    #[cfg(windows)]
    {
        tauri::async_runtime::spawn_blocking(move || {
            if let Some(v) = set {
                volume::set(v).ok()?;
            }
            volume::get().ok()
        })
        .await
        .ok()
        .flatten()
    }
    #[cfg(not(windows))]
    {
        let _ = set;
        None
    }
}

/// `with_cover`: include the cover (only when the track changes, it's heavier).
#[tauri::command]
pub async fn media_now_playing(with_cover: bool) -> Option<NowPlaying> {
    #[cfg(windows)]
    {
        tauri::async_runtime::spawn_blocking(move || imp::now_playing(with_cover).ok().flatten())
            .await
            .ok()
            .flatten()
    }
    #[cfg(not(windows))]
    {
        let _ = with_cover;
        None
    }
}

#[tauri::command]
pub async fn media_control(action: String, seek: Option<f64>) -> bool {
    #[cfg(windows)]
    {
        tauri::async_runtime::spawn_blocking(move || imp::control(&action, seek).unwrap_or(false))
            .await
            .unwrap_or(false)
    }
    #[cfg(not(windows))]
    {
        let _ = (action, seek);
        false
    }
}
