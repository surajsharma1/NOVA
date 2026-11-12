pragma Singleton
import QtQuick

QtObject {
    // palette
    readonly property color bg: "#0F1115"
    readonly property color surface: "#171A21"
    readonly property color raised: "#1E222B"
    readonly property color border: "#2A2F3A"
    readonly property color text: "#E6E8EE"
    readonly property color muted: "#8B93A7"
    readonly property color accent: "#7C5CFF"
    readonly property color accentSoft: "#2A2250"
    readonly property color success: "#3DD68C"
    readonly property color danger: "#FF5C6C"

    // shape + spacing (8px grid)
    readonly property int radiusCard: 12
    readonly property int radiusBtn: 8
    readonly property int sp: 8

    // motion
    readonly property int fast: 150
    readonly property int page: 200

    // type
    readonly property int fontBody: 14
    readonly property int fontSmall: 12
    readonly property int fontTitle: 22
    readonly property int fontHero: 30
}
