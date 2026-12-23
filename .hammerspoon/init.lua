hs.autoLaunch(true)

local recording = false
local ffmpegTask = nil

local whisperDir = os.getenv("HOME") .. "/.whisperx_daemon"
local audioFile = whisperDir .. "/recording.wav"
local ffmpegBin = "/opt/homebrew/bin/ffmpeg"
-- Use a known language for the fastest result. Set this to nil to enable
-- multilingual auto-detection (which adds roughly 0.36 seconds per clip).
local whisperLanguage = "en"

-- Preferred mic by name (substring match, case-insensitive), checked in order.
-- Falls back to whichever avfoundation audio device is listed first if none match.
local preferredMics = { "ARCANO", "MacBook.*Microphone" }
local ARCANO_DEVICE = ":ARCANO MARK-HI"
local cachedArcanoDevice = nil

local function hasExternalDisplay()
  for _, screen in ipairs(hs.screen.allScreens()) do
    local name = (screen:name() or ""):lower()
    if not name:match("built%-in") and not name:match("color lcd") then
      return true
    end
  end
  return false
end

-- Cache ARCANO at a desk setup. On the built-in display, scan every time because
-- the available on-the-go microphone can change between recordings.
local function pickMicDevice()
  local externalDisplay = hasExternalDisplay()
  if externalDisplay then
    cachedArcanoDevice = cachedArcanoDevice or ARCANO_DEVICE
    return cachedArcanoDevice, "ARCANO MARK-HI (cached)"
  end

  local listing = hs.execute(string.format('%q -f avfoundation -list_devices true -i "" 2>&1', ffmpegBin))
  local audioSection = listing:match("AVFoundation audio devices:(.*)") or ""
  local devices = {}
  for idx, name in audioSection:gmatch("%[(%d+)%]%s*([^\n]+)") do
    table.insert(devices, { idx = idx, name = name })
  end
  for _, pattern in ipairs(preferredMics) do
    for _, device in ipairs(devices) do
      if device.name:upper():match(pattern:upper()) then
        return ":" .. device.name, device.name
      end
    end
  end
  if devices[1] then
    return ":" .. devices[1].name, devices[1].name
  end
  return ":0", "default device (none detected)"
end

-- Use native banners for every status. Unlike hs.alert, which is centred,
-- macOS places Hammerspoon banners in the upper-right notification area.
local function showAlert(text, seconds)
  hs.notify.new({ title = "Whisper transcription", informativeText = text }):send()
end

-- Native macOS banners appear in the upper-right corner (subject to the
-- Hammerspoon notification setting in System Settings).
local function showNotification(title, text)
  hs.notify.new({ title = title, informativeText = text }):send()
end

-- The daemon takes ~20s to reload its model after any restart (crash, sleep/wake,
-- launchd relaunch). A request landing in that gap gets connection-refused, not a
-- real failure, so retry silently before surfacing "Daemon not responding".
local TRANSCRIBE_MAX_ATTEMPTS = 6
local TRANSCRIBE_RETRY_DELAY = 4

local function transcribe(attempt)
  attempt = attempt or 1
  local request = { path = audioFile }
  if whisperLanguage then request.language = whisperLanguage end
  hs.http.doAsyncRequest(
    "http://127.0.0.1:8765",
    "POST",
    hs.json.encode(request),
    { ["Content-Type"] = "application/json" },
    function(status, body, headers)
      if status <= 0 then
        if attempt < TRANSCRIBE_MAX_ATTEMPTS then
          hs.timer.doAfter(TRANSCRIBE_RETRY_DELAY, function() transcribe(attempt + 1) end)
        else
          showNotification("Whisper transcription", "Daemon not responding")
        end
        return
      end
      local ok, decoded = pcall(hs.json.decode, body)
      if not ok or not decoded then
        showNotification("Whisper transcription", "Bad daemon response")
        return
      end
      if decoded.error then
        showNotification("Whisper transcription error", decoded.error)
        return
      end
      -- Keep the text on the clipboard as a fallback, then paste it at the cursor.
      hs.pasteboard.setContents(decoded.text)
      if hs.accessibilityState() then
        hs.eventtap.keyStroke({"cmd"}, "v", 0)
        showNotification("Whisper transcription", decoded.text)
      else
        showNotification("Whisper transcription (copied, not pasted)",
          "Grant Hammerspoon Accessibility access to auto-paste. " .. decoded.text)
      end
    end
  )
end

-- A forgotten recording grows the clip and the daemon's memory use, so stop it
-- after this many seconds. The captured audio is still transcribed.
local MAX_RECORDING_SECONDS = 120
local recordingTimer = nil

local function stopRecording(message)
  recording = false
  if recordingTimer then
    recordingTimer:stop()
    recordingTimer = nil
  end
  if message then showAlert(message) end
  if ffmpegTask and ffmpegTask:isRunning() then
    ffmpegTask:interrupt()
  end
end

-- Wispr Flow owns Cmd+D. "new" leaves this hotkey off; change it to "bind" to turn it on.
hs.hotkey.new({"cmd"}, "D", function()
  if not recording then
    os.remove(audioFile)
    local micDevice, micName = pickMicDevice()
    local recordingReady = false
    local readinessOutput = ""
    ffmpegTask = hs.task.new(ffmpegBin, function(exitCode, stdOut, stdErr)
      ffmpegTask = nil
      transcribe()
    end, function(task, stdOut, stdErr)
      if task and recording and not recordingReady then
        readinessOutput = readinessOutput .. (stdErr or "")
        if readinessOutput:find("Output #0", 1, true) then
          recordingReady = true
          showAlert("Recording (" .. micName .. ")... (Cmd+D to stop)")
          return false
        end
        readinessOutput = readinessOutput:sub(-1024)
      end
      return true
    end, { "-hide_banner", "-nostdin", "-y", "-f", "avfoundation", "-i", micDevice, "-ar", "16000", "-ac", "1", audioFile })
    recording = true
    if not ffmpegTask:start() then
      recording = false
      ffmpegTask = nil
      showNotification("Whisper transcription", "Could not start the microphone recorder")
      return
    end
    recordingTimer = hs.timer.doAfter(MAX_RECORDING_SECONDS, function()
      if recording then
        stopRecording("Recording hit the 2-minute limit. Stopping...")
      end
    end)
  else
    stopRecording()
  end
end)

_G.whisperScreenWatcher = hs.screen.watcher.new(function()
  cachedArcanoDevice = nil
end)
_G.whisperScreenWatcher:start()
