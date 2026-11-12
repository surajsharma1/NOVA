import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import ".."
import "../components"

Item {
    id: root
    property int currentId: -1
    property bool pinned: false
    property bool loading: false

    function select(id) {
        flush()
        loading = true
        currentId = id
        var n = id >= 0 ? notesModel.load(id) : { title: "", body: "", pinned: false }
        titleField.text = n.title
        bodyArea.text = n.body
        pinned = n.pinned
        loading = false
    }
    function doSave() { if (currentId >= 0) notesModel.save(currentId, titleField.text, bodyArea.text) }
    function flush() { if (saveTimer.running) { saveTimer.stop(); doSave() } }
    function createNote() { select(notesModel.newNote()); titleField.forceActiveFocus() }
    function edited() { if (!loading && currentId >= 0) saveTimer.restart() }

    Component.onDestruction: flush()
    Timer { id: saveTimer; interval: 500; onTriggered: root.doSave() }   // autosave after 500 ms idle

    ConfirmDialog {
        id: confirm
        title: "Delete this note?"
        message: "This permanently removes the note from NOVA."
        onConfirmed: { saveTimer.stop(); notesModel.remove(root.currentId); root.select(-1) }
    }

    RowLayout {
        anchors.fill: parent
        anchors.margins: 24
        spacing: 24

        // ---- list column
        ColumnLayout {
            Layout.preferredWidth: 300
            Layout.fillHeight: true
            spacing: 12
            Text { text: "Notes"; color: Theme.text; font.pixelSize: Theme.fontTitle; font.bold: true }
            NField {
                Layout.fillWidth: true
                placeholderText: "Search notes…"
                onTextChanged: notesModel.setQuery(text)
            }
            NButton { text: "New note"; kind: "primary"; Layout.fillWidth: true; onClicked: root.createNote() }

            ListView {
                id: list
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                spacing: 4
                model: notesModel
                ScrollBar.vertical: ScrollBar {}
                delegate: Rectangle {
                    required property int noteId
                    required property string title
                    required property string preview
                    required property bool pinned
                    required property string updated
                    width: ListView.view.width
                    height: 72
                    radius: Theme.radiusBtn
                    color: noteId === root.currentId ? Theme.raised : (hover.hovered ? Theme.surface : "transparent")
                    border.color: noteId === root.currentId ? Theme.border : "transparent"
                    Behavior on color { ColorAnimation { duration: Theme.fast } }
                    ColumnLayout {
                        anchors.fill: parent
                        anchors.margins: 10
                        spacing: 2
                        RowLayout {
                            Layout.fillWidth: true
                            Text {
                                Layout.fillWidth: true
                                text: title || "Untitled"
                                color: title ? Theme.text : Theme.muted
                                font.pixelSize: 15; font.bold: true; elide: Text.ElideRight
                            }
                            Text { visible: pinned; text: "PIN"; color: Theme.accent; font.pixelSize: 10; font.bold: true }
                        }
                        Text { Layout.fillWidth: true; text: preview || "No content"; color: Theme.muted
                               font.pixelSize: Theme.fontSmall; elide: Text.ElideRight }
                        Text { text: updated; color: Theme.muted; font.pixelSize: 11; opacity: 0.7 }
                    }
                    HoverHandler { id: hover; cursorShape: Qt.PointingHandCursor }
                    TapHandler { onTapped: root.select(noteId) }
                }
                Text {
                    anchors.centerIn: parent
                    visible: list.count === 0
                    text: "No notes yet"
                    color: Theme.muted
                }
            }
        }

        // ---- editor
        Rectangle {
            Layout.fillWidth: true
            Layout.fillHeight: true
            radius: Theme.radiusCard
            color: Theme.surface
            border.color: Theme.border

            Text {
                anchors.centerIn: parent
                visible: root.currentId < 0
                text: "Select a note or create a new one"
                color: Theme.muted
                font.pixelSize: 15
            }
            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 20
                spacing: 12
                visible: root.currentId >= 0
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 8
                    TextField {
                        id: titleField
                        Layout.fillWidth: true
                        placeholderText: "Title"
                        color: Theme.text
                        placeholderTextColor: Theme.muted
                        selectionColor: Theme.accent
                        font.pixelSize: 20
                        font.bold: true
                        background: null
                        onTextChanged: root.edited()
                    }
                    NButton {
                        text: root.pinned ? "Unpin" : "Pin"
                        onClicked: { root.flush(); notesModel.togglePin(root.currentId); root.pinned = !root.pinned }
                    }
                    NButton { text: "Delete"; kind: "danger"; onClicked: confirm.open() }
                }
                Rectangle { Layout.fillWidth: true; height: 1; color: Theme.border }
                ScrollView {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    TextArea {
                        id: bodyArea
                        placeholderText: "Start typing — saved automatically"
                        color: Theme.text
                        placeholderTextColor: Theme.muted
                        selectionColor: Theme.accent
                        font.pixelSize: 15
                        wrapMode: TextEdit.Wrap
                        background: null
                        onTextChanged: root.edited()
                    }
                }
            }
        }
    }
}
