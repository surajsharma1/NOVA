import QtQuick
import QtQuick.Controls
import ".."

TextField {
    id: control
    implicitHeight: 40
    color: Theme.text
    placeholderTextColor: Theme.muted
    selectionColor: Theme.accent
    font.pixelSize: Theme.fontBody
    leftPadding: 12
    rightPadding: 12
    background: Rectangle {
        radius: Theme.radiusBtn
        color: Theme.surface
        border.width: 1
        border.color: control.activeFocus ? Theme.accent : Theme.border
        Behavior on border.color { ColorAnimation { duration: Theme.fast } }
    }
}
