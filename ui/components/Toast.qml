import QtQuick
import ".."

// Non-blocking error/info message at the bottom of the window.
Rectangle {
    id: toast
    property color tone: Theme.danger
    function show(msg, color) {
        label.text = msg
        tone = color || Theme.danger
        opacity = 1
        hideTimer.restart()
    }
    width: Math.min(parent.width - 48, label.implicitWidth + 40)
    height: 44
    radius: Theme.radiusBtn
    color: Theme.raised
    border.color: tone
    opacity: 0
    visible: opacity > 0
    Behavior on opacity { NumberAnimation { duration: Theme.fast } }
    Text {
        id: label
        anchors.centerIn: parent
        width: toast.width - 32
        color: Theme.text
        font.pixelSize: Theme.fontBody
        elide: Text.ElideRight
        horizontalAlignment: Text.AlignHCenter
    }
    Timer { id: hideTimer; interval: 4500; onTriggered: toast.opacity = 0 }
}
