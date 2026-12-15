import QtQuick
import QtQuick.Effects
import QtQuick.Layouts
import QtQuick.Controls.Basic

// The porting page. Generic: it reads everything from the selected game's port.json.
Flickable {
    id: page
    required property var app
    property bool active: false
    readonly property var g: app.game
    property string path: ""
    property var check: ({ ok: false, error: "" })
    readonly property bool soon: g ? g.status === "soon" : false
    readonly property bool needKeys: g ? g.needs_keys && !app.settingsState.keys : false
    // 1.2.0: an app (homebrew, port.json "kind": "app") needs no game files; it picks the NSP's title ID instead.
    readonly property bool isApp: g ? g.kind === "app" : false
    readonly property bool ready: g && (isApp || check.ok) && g.blocked === "" && !soon && !needKeys
    property bool tidRandom: false
    property string randomId: ""
    property bool regenAfterBuild: false
    // 1.1.0: the port's build options (port.json "options"), shown once the game files are found. Each starts at the
    // port's recommended choice.
    readonly property var options: g && g.options ? g.options : []
    property var chosen: ({})
    readonly property bool allRecommended: {
        for (var i = 0; i < options.length; i++)
            if (chosen[options[i].id] !== undefined && chosen[options[i].id] !== options[i].default) return false
        return true
    }
    function choiceIndex(o) {
        var v = chosen[o.id] !== undefined ? chosen[o.id] : o.default
        for (var i = 0; i < o.choices.length; i++) if (o.choices[i].value === v) return i
        return 0
    }
    function choiceModel(o) {
        return o.choices.map(function (c) {
            return { value: c.value, label: c.value === o.default ? c.label + "  (recommended)" : c.label }
        })
    }
    function choose(id, value) { var c = Object.assign({}, chosen); c[id] = value; chosen = c }

    clip: true
    contentWidth: width
    contentHeight: col.implicitHeight + 56
    boundsBehavior: Flickable.StopAtBounds
    ScrollBar.vertical: ScrollBar { }

    onGChanged: {
        path = (typeof startPath !== "undefined" && startPath !== "" && g) ? startPath : ""
        check = ({ ok: false, error: "" }); chosen = ({}); contentY = 0
        tidRandom = app.settingsState.random_title_id === true
        randomId = (g && g.kind === "app") ? bridge.randomTitleId() : ""
    }
    // With "random title ID for every build" on, each finished build leaves a fresh ID for the next one.
    Connections {
        target: bridge
        function onBusyChanged() {
            if (!bridge.busy && page.regenAfterBuild) { page.regenAfterBuild = false; page.randomId = bridge.randomTitleId() }
        }
    }
    onPathChanged: validate.restart()
    Timer {
        id: validate; interval: 220
        onTriggered: {
            if (!page.g || page.path.trim() === "") { page.check = ({ ok: false, error: "" }); return }
            page.check = JSON.parse(bridge.inspectGame(JSON.stringify({ id: page.g.id, path: page.path.trim() })))
        }
    }

    function setPathFromUrl(u) {
        var s = decodeURIComponent(u.toString().replace(/^file:\/\/\//, ""))
        path = s.replace(/\//g, "\\")
    }
    function begin(dry) {
        var values = {}
        for (var i = 0; i < options.length; i++)
            values[options[i].id] = chosen[options[i].id] !== undefined ? chosen[options[i].id] : options[i].default
        var args = { id: g.id, path: isApp ? "" : path.trim(), options: values }
        if (isApp && tidRandom) args.title_id = randomId
        var r = JSON.parse(bridge.start(JSON.stringify(args), dry))
        if (!r.ok) { app.toast(r.error, "bad"); return }
        if (isApp && tidRandom && !dry && app.settingsState.random_title_id === true) regenAfterBuild = true
        app.op.begin((dry ? "Preview: " : "Setting up ") + g.name, dry)
    }

    ColumnLayout {
        id: col
        x: 32; y: 20
        width: page.width - 64
        spacing: 14

        // Header: back, icon, title
        RowLayout {
            Layout.fillWidth: true; spacing: 16
            Btn { kind: "ghost"; glyph: ""; text: "Library"; onClicked: page.app.go(0) }
            Item { Layout.fillWidth: true }
        }
        RowLayout {
            Layout.fillWidth: true; spacing: 18
            Item {
                Layout.preferredWidth: 84; Layout.preferredHeight: 84
                Image {
                    anchors.fill: parent; source: page.g ? page.g.icon : ""; sourceSize: Qt.size(192, 192)
                    fillMode: Image.PreserveAspectCrop
                    layer.enabled: true; layer.effect: MultiEffect { maskEnabled: true; maskSource: gmask }
                }
                Item { id: gmask; width: 84; height: 84; visible: false; layer.enabled: true
                    Rectangle { anchors.fill: parent; radius: 18 } }
            }
            ColumnLayout {
                spacing: 4
                RowLayout {
                    spacing: 10
                    Text { text: page.g ? page.g.name : ""; color: Theme.text; font.family: Theme.fontDisplay; font.pixelSize: 30; font.weight: Font.DemiBold; font.letterSpacing: -0.5 }
                    Chip { visible: page.g && page.g.version !== ""; text: page.g ? "v" + page.g.version : ""; tone: "neutral" }
                    Chip { visible: page.isApp; text: "Latest release"; tone: "neutral" }
                    Chip { visible: page.soon; text: "Coming soon"; tone: "accent" }
                    Chip { visible: page.g && page.g.blocked !== ""; text: "Update app"; tone: "bad" }
                }
                Text { text: page.g ? page.g.tagline : ""; color: Theme.textDim; font.family: Theme.font; font.pixelSize: 15 }
            }
            Item { Layout.fillWidth: true }
        }

        Text {
            Layout.fillWidth: true; wrapMode: Text.WordWrap
            text: page.g ? page.g.about : ""
            color: Theme.textDim; font.family: Theme.font; font.pixelSize: 14; lineHeight: 1.25
        }

        // 1. Game files
        Card {
            Layout.fillWidth: true; revealOn: page.active; order: 1
            visible: !page.soon && !page.isApp
            ColumnLayout {
                width: parent.width; spacing: 12
                RowLayout {
                    Layout.fillWidth: true
                    Text { text: "Your game files"; color: Theme.text; font.family: Theme.font; font.pixelSize: 16; font.weight: Font.DemiBold; Layout.fillWidth: true }
                    Chip { visible: page.check.ok; text: "Found: " + (page.check.label || ""); tone: "good"; glyph: "" }
                }
                Text { text: (page.g && page.g.input && page.g.input.hint) || ""; color: Theme.textDim; font.family: Theme.font; font.pixelSize: 13; Layout.fillWidth: true; wrapMode: Text.WordWrap }
                RowLayout {
                    Layout.fillWidth: true; spacing: 8
                    Field {
                        id: pathField
                        Layout.fillWidth: true; mono: true
                        placeholderText: "Drop the game file or folder here, or browse"
                        text: page.path
                        invalid: page.path.trim() !== "" && !page.check.ok
                        onTextEdited: page.path = text
                    }
                    Btn { text: "File"; glyph: ""; onClicked: { var p = dialogs.pickFile("Choose the game file", "All files (*)"); if (p) page.path = p.replace(/\//g, "\\") } }
                    Btn { text: "Folder"; glyph: ""; onClicked: { var p = dialogs.pickFolder(""); if (p) page.path = p.replace(/\//g, "\\") } }
                }
                Text {
                    visible: page.path.trim() !== "" && !page.check.ok && (page.check.error || "") !== ""
                    text: page.check.error || ""; color: Theme.bad
                    font.family: Theme.font; font.pixelSize: 13; Layout.fillWidth: true; wrapMode: Text.WordWrap
                }
            }
            DropArea {
                anchors.fill: parent
                onDropped: function (d) { if (d.hasUrls) page.setPathFromUrl(d.urls[0]) }
            }
        }

        // 1b. Settings for this build (1.1.0): shown once the game files are found
        Card {
            Layout.fillWidth: true; revealOn: page.active && page.check.ok; order: 2
            visible: !page.soon && page.check.ok && page.options.length > 0
            ColumnLayout {
                width: parent.width; spacing: 12
                RowLayout {
                    Layout.fillWidth: true; spacing: 10
                    Text { text: "Graphics settings"; color: Theme.text; font.family: Theme.font; font.pixelSize: 16; font.weight: Font.DemiBold; Layout.fillWidth: true }
                    Chip { visible: page.allRecommended; text: "Recommended"; tone: "good"; glyph: "" }
                    Btn { visible: !page.allRecommended; text: "Use recommended"; kind: "ghost"; onClicked: page.chosen = ({}) }
                }
                Text {
                    text: "The recommended settings are the ones this port was tested with. You can change them for your build."
                    color: Theme.textDim; font.family: Theme.font; font.pixelSize: 13; Layout.fillWidth: true; wrapMode: Text.WordWrap
                }
                Repeater {
                    model: page.options
                    delegate: RowLayout {
                        required property var modelData
                        Layout.fillWidth: true; spacing: 14
                        ColumnLayout {
                            Layout.fillWidth: true; spacing: 2
                            Text { text: modelData.label; color: Theme.text; font.family: Theme.font; font.pixelSize: 14 }
                            Text { visible: modelData.hint !== ""; text: modelData.hint; color: Theme.textDim; font.family: Theme.font; font.pixelSize: 12; Layout.fillWidth: true; wrapMode: Text.WordWrap }
                        }
                        Combo {
                            Layout.preferredWidth: 260
                            controlled: true
                            model: page.choiceModel(modelData)
                            currentIndex: page.choiceIndex(modelData)
                            onActivated: function (i) { page.choose(modelData.id, modelData.choices[i].value) }
                        }
                    }
                }
            }
        }

        // 1c. Title ID (1.2.0, apps only): the app's own, or a random one for a separate copy
        Card {
            Layout.fillWidth: true; revealOn: page.active && page.isApp; order: 1
            visible: !page.soon && page.isApp
            ColumnLayout {
                width: parent.width; spacing: 12
                RowLayout {
                    Layout.fillWidth: true; spacing: 10
                    Text { text: "Title ID"; color: Theme.text; font.family: Theme.font; font.pixelSize: 16; font.weight: Font.DemiBold; Layout.fillWidth: true }
                    Chip { visible: page.app.settingsState.random_title_id === true; text: "Random for every build"; tone: "info" }
                }
                Text {
                    text: page.tidRandom
                          ? "A new title: it installs next to any copy you already have, with its own HOME Menu icon."
                          : "The app's own ID. It replaces a copy installed with the same ID, such as the forwarder from the app's release."
                    color: Theme.textDim; font.family: Theme.font; font.pixelSize: 13; Layout.fillWidth: true; wrapMode: Text.WordWrap
                }
                RowLayout {
                    Layout.fillWidth: true; spacing: 10
                    Combo {
                        Layout.preferredWidth: 260
                        controlled: true
                        model: [ { value: "own", label: "The app's own ID" }, { value: "random", label: "A random ID" } ]
                        currentIndex: page.tidRandom ? 1 : 0
                        onActivated: function (i) { page.tidRandom = i === 1 }
                    }
                    Text {
                        id: tidText
                        text: page.tidRandom ? page.randomId : (page.g ? page.g.title_id : "")
                        color: Theme.text; font.family: Theme.mono; font.pixelSize: 15; font.letterSpacing: 0.6
                        Layout.leftMargin: 6
                        Behavior on text {
                            SequentialAnimation {
                                NumberAnimation { target: tidText; property: "opacity"; to: 0; duration: Theme.fast; easing.type: Easing.OutCubic }
                                PropertyAction { }
                                NumberAnimation { target: tidText; property: "opacity"; to: 1; duration: Theme.base; easing.type: Easing.OutCubic }
                            }
                        }
                    }
                    Btn {
                        visible: page.tidRandom; kind: "ghost"; glyph: "\uE72C"; text: "New ID"
                        onClicked: page.randomId = bridge.randomTitleId()
                    }
                    Item { Layout.fillWidth: true }
                }
            }
        }

        // 2. What will happen
        Card {
            Layout.fillWidth: true; revealOn: page.active; order: 3
            ColumnLayout {
                width: parent.width; spacing: 10
                Text { text: page.soon ? "Status" : "What happens"; color: Theme.text; font.family: Theme.font; font.pixelSize: 16; font.weight: Font.DemiBold }
                Repeater {
                    model: page.soon ? [] : (page.g ? page.g.steps : [])
                    delegate: RowLayout {
                        required property string modelData
                        required property int index
                        spacing: 12
                        Rectangle { Layout.preferredWidth: 22; Layout.preferredHeight: 22; radius: 11; color: Theme.surfaceHi
                            Text { anchors.centerIn: parent; text: index + 1; color: Theme.textDim; font.family: Theme.font; font.pixelSize: 11; font.weight: Font.DemiBold } }
                        Text { text: modelData; color: Theme.text; font.family: Theme.font; font.pixelSize: 14 }
                    }
                }
                Repeater {
                    model: page.g ? page.g.notes : []
                    delegate: Text { required property string modelData; text: modelData; color: Theme.textDim; font.family: Theme.font; font.pixelSize: 13; Layout.fillWidth: true; wrapMode: Text.WordWrap }
                }
                Text { visible: page.g && page.g.blocked !== ""; text: "This port " + (page.g ? page.g.blocked : "") + "."; color: Theme.bad; font.family: Theme.font; font.pixelSize: 13; Layout.fillWidth: true; wrapMode: Text.WordWrap }
            }
        }

        // 3. Output
        Card {
            Layout.fillWidth: true; revealOn: page.active; order: 4
            visible: !page.soon
            ColumnLayout {
                width: parent.width; spacing: 10
                Text { text: "Result"; color: Theme.text; font.family: Theme.font; font.pixelSize: 16; font.weight: Font.DemiBold }
                Text { text: page.g ? page.g.outputs : ""; color: Theme.textDim; font.family: Theme.font; font.pixelSize: 13; Layout.fillWidth: true; wrapMode: Text.WordWrap }
                RowLayout {
                    Layout.fillWidth: true; spacing: 8
                    Field { Layout.fillWidth: true; mono: true; readOnly: true; text: page.app.settingsState.output_dir || "" }
                    Btn { text: "Change"; onClicked: { var p = dialogs.pickFolder(page.app.settingsState.output_dir || ""); if (p) page.app.saveSettings({ output_dir: p.replace(/\//g, "\\") }) } }
                }
                RowLayout {
                    visible: page.needKeys; spacing: 10
                    Chip { text: "prod.keys needed"; tone: "accent"; glyph: "" }
                    Btn { text: "Open Settings"; kind: "ghost"; onClicked: page.app.go(1) }
                }
            }
        }

        RowLayout {
            Layout.fillWidth: true; spacing: 10
            visible: !page.soon
            Item { Layout.fillWidth: true }
            Btn { text: "Build NSP"; kind: "primary"; glyph: ""; enabled: page.ready && !bridge.busy; busy: bridge.busy; onClicked: page.begin(false) }
        }
    }
}
