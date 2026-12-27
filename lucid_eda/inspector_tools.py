from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDockWidget, QHBoxLayout, QInputDialog, QLineEdit, QListWidget, QListWidgetItem,
    QMessageBox, QPushButton, QTabWidget, QVBoxLayout, QWidget,
)

from . import project
from .schematic.graphics import ComponentItem, JunctionItem, NoteItem
from .schematic.model import Endpoint
from .schematic.network import PATH_SEPARATOR, build_network, readable_path

ISSUE_KEY_ROLE = int(Qt.ItemDataRole.UserRole) + 1


class InspectorTools:
    def setup_inspector(self):
        self.inspector = QDockWidget("Şema inceleme", self)
        self.inspector.setObjectName("schematicInspector")
        self.inspector_tabs = QTabWidget()
        self.inspector.setWidget(self.inspector_tabs)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.inspector)
        self.inspector.hide()

        search_tab = QWidget()
        column = QVBoxLayout(search_tab)
        self.find_field = QLineEdit()
        self.find_field.setPlaceholderText("Bileşen, değer, pin veya net ara")
        self.find_field.textChanged.connect(self.update_find_list)
        column.addWidget(self.find_field)
        self.find_list = self.location_list()
        column.addWidget(self.find_list)
        self.find_field.returnPressed.connect(self.activate_first_result)
        self.inspector_tabs.addTab(search_tab, "Bul")
        self.net_list = self.location_list()
        self.inspector_tabs.addTab(self.net_list, "Net")
        issues_tab = QWidget()
        issues_layout = QVBoxLayout(issues_tab)
        self.issue_filter = QComboBox()
        self.issue_filter.setAccessibleName("Uyarı türü")
        self.issue_filter.addItem("Tüm uyarı türleri", "")
        for rule, name in project.ERC_RULES.items():
            self.issue_filter.addItem(name, rule)
        self.issue_filter.currentIndexChanged.connect(self.update_issues)
        issues_layout.addWidget(self.issue_filter)
        self.include_accepted_issues = QCheckBox("Kabul edilenleri göster")
        self.include_accepted_issues.toggled.connect(self.update_issues)
        issues_layout.addWidget(self.include_accepted_issues)
        self.issues_list = self.location_list()
        self.issues_list.currentItemChanged.connect(self.update_issue_buttons)
        issues_layout.addWidget(self.issues_list, 1)
        actions = QHBoxLayout()
        self.accept_issue_button = QPushButton("Gerekçeyle kabul et…")
        self.accept_issue_button.clicked.connect(self.accept_issue)
        actions.addWidget(self.accept_issue_button)
        self.restore_issue_button = QPushButton("Kabulü kaldır")
        self.restore_issue_button.clicked.connect(self.restore_issue)
        actions.addWidget(self.restore_issue_button)
        issues_layout.addLayout(actions)
        self.inspector_tabs.addTab(issues_tab, "Kontrol")
        self.inspector_tabs.currentChanged.connect(lambda _: self.refresh_issue_markers())
        self.inspector.visibilityChanged.connect(lambda _: self.refresh_issue_markers())
        self.update_issue_buttons()

    def location_list(self):
        listing = QListWidget()
        listing.itemClicked.connect(self.follow_location)
        listing.itemActivated.connect(self.follow_location)
        return listing


    def live_pages(self):
        return {name: scene.schematic for name, scene in self.sheet_scenes.items()}

    def net_members(self, name, endpoint):
        network, location = self.active_network(name)
        return network.at(location, endpoint)

    def highlighted_members(self, scene, endpoint):
        name = next((name for name, sheet in self.sheet_scenes.items() if scene is sheet), None)
        if name is None:
            return scene.schematic.net_at(endpoint)
        network, location = self.active_network(name)
        return {pin for path, pin in network.at(location, endpoint) if path == location}

    def open_inspector(self, tab):
        self.inspector_tabs.setCurrentIndex(tab)
        self.inspector.show()
        self.refresh_inspector()
        if tab == 0:
            self.find_field.setFocus()
            self.find_field.selectAll()

    def refresh_inspector(self):
        if self.inspector.isVisible():
            self.update_find_list()
            self.update_net_list()
            self.update_issues()

    def refresh_issue_markers(self):
        if self.inspector.isVisible() and self.inspector_tabs.currentIndex() == 2:
            self.update_issues()
        else:
            self.scene.set_issue_points(())

    def push_location(self, listing, label, page, endpoint, location=None):
        item = QListWidgetItem(label, listing)
        item.setData(Qt.ItemDataRole.UserRole, (page, endpoint.ref, endpoint.pin, location))
        return item

    def activate_first_result(self):
        if self.find_list.count():
            self.follow_location(self.find_list.currentItem() or self.find_list.item(0))

    def follow_location(self, item):
        data = item.data(Qt.ItemDataRole.UserRole)
        if not data:
            return
        page, ref, pin, location = data
        self.navigate_to(page, Endpoint(ref, pin), location)

    def navigate_to(self, page, endpoint, location=None):
        if page not in self.sheet_scenes:
            return
        self.switch_sheet(page)
        self.hierarchy_location = location
        self.refresh_issue_markers()
        ref, pin = endpoint.ref, endpoint.pin
        scene = self.scene
        scene.set_tool("select")
        scene.clearSelection()
        if pin and ref in scene.parts and pin in scene.parts[ref].pins:
            endpoint = Endpoint(ref, pin)
            self.view.centerOn(*scene.schematic.position_of(endpoint))
            scene.inspect_net(endpoint)
        elif ref in scene.parts:
            part = scene.parts[ref]
            part.setSelected(True)
            self.view.centerOn(part)
        elif ref in scene.junction_items:
            self.view.centerOn(scene.junction_items[ref])
            scene.inspect_net(Endpoint(ref, ""))

    def update_find_list(self):
        query = self.find_field.text().strip().casefold()
        self.find_list.clear()
        if not query:
            return
        for page, sheet in self.live_pages().items():
            for component in sheet.components.values():
                symbol = sheet.symbol(component.kind)
                if query in f"{component.ref} {symbol.name} {component.value}".casefold():
                    self.push_location(self.find_list, f"{page} · {component.ref} · {component.value}", page, Endpoint(component.ref, ""))
                for pin in symbol.pins:
                    if query in f"{pin.key} {pin.label} {component.ref}.{pin.key}".casefold():
                        self.push_location(
                            self.find_list, f"{page} · {component.ref}.{pin.key} · {pin.label}", page, Endpoint(component.ref, pin.key),
                        )
        network = build_network(self.live_pages(), self.project.module_pages)
        for group in network.nets:
            direct = sorted((path, endpoint) for path, endpoint in group
                            if PATH_SEPARATOR not in path and endpoint.pin)
            if not direct:
                continue
            names = sorted({network.pages[path].network_name(endpoint) for path, endpoint in group
                            if endpoint.pin and network.pages[path].network_name(endpoint)})
            refs = sorted({f"{network.origins[path]} {endpoint.ref}.{endpoint.pin}"
                           for path, endpoint in group if endpoint.pin})
            haystack = " ".join((*names, *refs)).casefold()
            if query not in haystack:
                continue
            path, endpoint = direct[0]
            title = " / ".join(names) if names else "Adsız net"
            self.push_location(self.find_list, f"{title} · {len(group)} uç · {refs[0]}",
                               network.origins[path], endpoint, path)

    def update_net_list(self):
        self.net_list.clear()
        seed = self.scene.highlight_seed
        if seed is None:
            self.net_list.addItem("Net için şemadaki bir pine veya kabloya tıkla.")
            return
        network, location = self.active_network()
        for path, pin in sorted(network.at(location, seed)):
            if pin.pin:
                sheet = network.pages[path]
                label = sheet.pin(pin).label
                self.push_location(
                    self.net_list, f"{readable_path(path)} · {pin.ref}.{pin.pin} · {label or sheet.components[pin.ref].value}",
                    network.origins[path], pin, path,
                )

    def update_issues(self):
        selected = self.selected_issue_key()
        rule = self.issue_filter.currentData()
        accepted_count = 0
        self.issues_list.clear()
        pages = self.live_pages()
        network = build_network(pages, self.project.module_pages)
        points = []
        active_path = self.hierarchy_location or self.sheet_name
        show_points = self.inspector.isVisible() and self.inspector_tabs.currentIndex() == 2
        for issue in project.erc_issues(pages, network):
            if rule and issue.rule != rule:
                continue
            reason = self.project.erc_decisions.get(issue.key)
            if show_points and not reason and issue.rule in project.CANVAS_RULES and issue.page == active_path:
                points.append(network.pages[issue.page].position_of(issue.endpoint))
            if reason:
                accepted_count += 1
                if not self.include_accepted_issues.isChecked():
                    continue
            label = f"Kabul edildi · {issue.label}" if reason else issue.label
            item = self.push_location(self.issues_list, label, network.origins[issue.page], issue.endpoint, issue.page)
            item.setData(ISSUE_KEY_ROLE, issue.key)
            if reason:
                item.setToolTip(reason)
            if selected == issue.key:
                self.issues_list.setCurrentItem(item)
        if not self.issues_list.count():
            self.issues_list.addItem(
                f"{accepted_count} kabul edilen uyarı gizli." if accepted_count else "Bu filtrede uyarı bulunamadı."
            )
        self.update_issue_buttons()
        self.scene.set_issue_points(points)

    def selected_issue_key(self):
        item = self.issues_list.currentItem()
        return item.data(ISSUE_KEY_ROLE) if item is not None else None

    def update_issue_buttons(self):
        key = self.selected_issue_key()
        accepted = key is not None and key in self.project.erc_decisions
        self.accept_issue_button.setEnabled(key is not None)
        self.accept_issue_button.setText("Gerekçeyi düzenle…" if accepted else "Gerekçeyle kabul et…")
        self.restore_issue_button.setEnabled(accepted)

    def accept_issue(self):
        key = self.selected_issue_key()
        if key is None:
            return
        previous = self.project.erc_decisions.get(key, "")
        reason, ok = QInputDialog.getMultiLineText(self, "Şema uyarısını kabul et", "Gerekçe", previous)
        reason = reason.strip()
        if not ok or reason == previous:
            return
        if not 1 <= len(reason) <= 500:
            QMessageBox.warning(self, "Uyarı kabul edilmedi", "1 ile 500 karakter arasında bir gerekçe gir.")
            return
        self.project.erc_decisions[key] = reason
        self.structure_dirty = True
        self.refresh()

    def restore_issue(self):
        key = self.selected_issue_key()
        if key in self.project.erc_decisions:
            del self.project.erc_decisions[key]
            self.structure_dirty = True
            self.refresh()

