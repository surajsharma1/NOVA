import QtQuick
import QtQuick.Controls
import ".."

// kind: "primary" | "ghost" | "danger"
Button {
    id: control
    property string kind: "ghost"
    readonly property color base: kind === "primary" ? Theme.accent
                                : kind === "danger" ? Theme.danger : Theme.raised
    implicitHeight: 40
    implicitWidth: Math.max(88, label.implicitWidth + 32)
    hoverEnabled: true
    font.pixelSize: Theme.fontBody

    contentItem: Text {
        id: label
        text: control.text
        font: control.font
        color: control.kind === "ghost" ? Theme.text : "#FFFFFF"
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
    }
    background: Rectangle {
        radius: Theme.radiusBtn
        color: control.down ? Qt.darker(control.base, 1.2)
             : control.hovered ? Qt.lighter(control.base, 1.15) : control.base
        border.width: control.kind === "ghost" ? 1 : 0
        border.color: Theme.border
        opacity: control.enabled ? 1 : 0.45
        Behavior on color { ColorAnimation { duration: Theme.fast } }
    }
    HoverHandler { cursorShape: Qt.PointingHandCursor }
}
