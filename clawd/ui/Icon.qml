import QtQuick

// Icon by its Material name, e.g. Icon { name: "wifi" }. Drawn with the Apple-style
// Framework7 icon font (share/icons, MIT); names it doesn't have fall back to Material Symbols.
Text {
    property string name: ""
    property int size: 16
    property bool filled: false     // only for the Material fallback
    readonly property var apple: ({
        keyboard: "keyboard", hand: "hand_raised_fill", mic: "mic_fill", sparkles: "sparkles", send: "arrow_up", check: "checkmark_alt",
        add: "plus", remove: "minus", close: "xmark", search: "search", refresh: "arrow_clockwise", restart_alt: "arrow_2_circlepath",
        alarm: "alarm_fill", timer: "timer", av_timer: "timer", schedule: "clock_fill", today: "calendar_today", calendar_month: "calendar",
        apps: "square_grid_2x2_fill", settings: "gear_alt_fill", tune: "slider_horizontal_3", menu: "slider_horizontal_3",
        arrow_back: "chevron_left", chevron_left: "chevron_left", chevron_right: "chevron_right", open_in_new: "square_arrow_up",
        battery_0_bar: "battery_0", battery_1_bar: "battery_25", battery_2_bar: "battery_25", battery_3_bar: "battery_25",
        battery_4_bar: "battery_100", battery_5_bar: "battery_100", battery_6_bar: "battery_100", battery_full: "battery_100",
        bedtime: "moon_fill", nightlight: "moon_stars_fill", do_not_disturb_on: "moon_fill", solitude: "snow",
        bolt: "bolt_fill", light_mode: "sun_max_fill", brightness_low: "sun_min_fill", sunny: "sun_max_fill",
        cloud: "cloud_fill", foggy: "cloud_fog_fill", mist: "cloud_fog_fill", partly_cloudy_day: "cloud_sun_fill", rainy: "cloud_rain_fill",
        shower: "cloud_drizzle_fill", thunderstorm: "cloud_bolt_rain_fill", weather_snowy: "cloud_snow_fill", thermostat: "thermometer",
        content_paste: "doc_on_clipboard_fill", content_paste_off: "doc_on_clipboard", delete_sweep: "trash_fill", description: "doc_text_fill",
        dock_to_bottom: "rectangle_dock", space_dashboard: "rectangle_3_offgrid_fill", workspaces: "rectangle_3_offgrid_fill", zoom_in: "textformat_size",
        lock: "lock_fill", key: "lock_fill", visibility: "eye_fill", visibility_off: "eye_slash_fill", location_on: "location_fill",
        lyrics: "quote_bubble_fill", music_note: "music_note_2", headset: "headphones", notifications: "bell_fill",
        play_arrow: "play_fill", pause: "pause_fill", stop: "stop_fill", skip_next: "forward_fill", skip_previous: "backward_fill",
        power_settings_new: "power", screen_record: "smallcircle_fill_circle", photo_camera: "camera_viewfinder", night_warm: "sunset_fill", crop: "crop",
        capture_screen: "device_laptop", capture_text: "doc_text_viewfinder", videocam: "videocam_fill", school: "book_fill", wallpaper: "photo_fill",
        volume_off: "speaker_slash_fill", volume_mute: "speaker_fill", volume_down: "speaker_1_fill", volume_up: "speaker_2_fill",
        wifi: "wifi", signal_wifi_4_bar: "wifi", wifi_off: "wifi_slash", wifi_find: "wifi_exclamationmark"
    })
    readonly property bool isApple: name in apple
    text: isApple ? apple[name] : name
    color: Style.text
    font.family: isApple ? appleFont.name : "Material Symbols Rounded"
    font.pixelSize: size
    font.variableAxes: isApple ? ({}) : ({ "FILL": filled ? 1 : 0, "wght": 600, "opsz": 20 })
    horizontalAlignment: Text.AlignHCenter
    verticalAlignment: Text.AlignVCenter
    FontLoader { id: appleFont; source: "share/icons/Framework7Icons-Regular.ttf" }
}
