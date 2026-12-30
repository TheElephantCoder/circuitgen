"""Searchable desktop help window: topic list, live search, content pane."""
from __future__ import annotations

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices, QShowEvent
from PySide6.QtWidgets import (
    QDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QPushButton, QSplitter, QStackedWidget, QTextBrowser, QVBoxLayout,
    QWidget,
)

from circuitgen import __version__

from .help_topics import HELP_TOPICS, HelpTopic, search_topics
from .theme import SPACE

_DOCS_PAGES = (
    ("Getting Started", "getting-started"),
    ("Examples", "examples"),
    ("Command Line", "command-line"),
)


class HelpDialog(QDialog):
    """Help topics with live search; content comes from ``help_topics``."""

    def __init__(self, parent, topics: tuple[HelpTopic, ...] = HELP_TOPICS) -> None:
        super().__init__(parent)
        self.topics = topics
        self.setWindowTitle("CircuitGen Help")
        self.resize(820, 560)
        self.setMinimumSize(560, 400)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(2 * SPACE, 2 * SPACE, 2 * SPACE, 2 * SPACE)
        layout.setSpacing(SPACE)

        self.search = QLineEdit()
        self.search.setPlaceholderText("Search help topics")
        self.search.setAccessibleName("Search help topics")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._refresh_topics)
        layout.addWidget(self.search)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        self.topic_list = QListWidget()
        self.topic_list.setObjectName("helpTopics")
        self.topic_list.setAccessibleName("Help topics")
        self.topic_list.currentItemChanged.connect(self._show_topic)
        self.empty_label = QLabel()
        self.empty_label.setProperty("muted", True)
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setWordWrap(True)
        self.topic_pages = QStackedWidget()
        self.topic_pages.addWidget(self.topic_list)
        self.topic_pages.addWidget(self.empty_label)
        splitter.addWidget(self.topic_pages)

        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(SPACE, 0, 0, 0)
        content_layout.setSpacing(SPACE)
        self.topic_title = QLabel()
        self.topic_title.setTextFormat(Qt.TextFormat.PlainText)
        font = self.topic_title.font()
        font.setPointSizeF(14)
        font.setBold(True)
        self.topic_title.setFont(font)
        content_layout.addWidget(self.topic_title)
        self.viewer = QTextBrowser()
        self.viewer.setObjectName("helpContent")
        self.viewer.setAccessibleName("Help topic content")
        self.viewer.setOpenExternalLinks(True)
        content_layout.addWidget(self.viewer, 1)
        splitter.addWidget(content)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 3)
        splitter.setSizes([220, 560])
        layout.addWidget(splitter, 1)

        docs = QHBoxLayout()
        docs.addWidget(QLabel("Online documentation:"))
        for label, page in _DOCS_PAGES:
            button = QPushButton(label)
            button.setProperty("variant", "secondary")
            button.clicked.connect(lambda checked=False, path=page: QDesktopServices.openUrl(
                QUrl(f"https://ishaan-kumar0.github.io/circuitgen/docs/{path}")
            ))
            docs.addWidget(button)
        docs.addStretch()
        close = QPushButton("Close")
        close.setProperty("variant", "secondary")
        close.clicked.connect(self.close)
        docs.addWidget(close)
        layout.addLayout(docs)

        self._refresh_topics("")

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self.search.setFocus()
        self.search.selectAll()

    def select_topic(self, topic_id: str) -> bool:
        """Show ``topic_id``, clearing any search that hides it."""
        if topic_id not in {topic.id for topic in self.topics}:
            return False
        if self.search.text():
            # Clearing triggers a refresh with the full topic list.
            self.search.clear()
        for row in range(self.topic_list.count()):
            if self.topic_list.item(row).data(Qt.ItemDataRole.UserRole) == topic_id:
                self.topic_list.setCurrentRow(row)
                return True
        return False

    def _refresh_topics(self, query: str) -> None:
        current = self.topic_list.currentItem()
        current_id = current.data(Qt.ItemDataRole.UserRole) if current else None
        matches = search_topics(query, self.topics)
        self.topic_list.clear()
        for topic in matches:
            item = QListWidgetItem(topic.title)
            item.setData(Qt.ItemDataRole.UserRole, topic.id)
            self.topic_list.addItem(item)
        if matches:
            self.topic_pages.setCurrentWidget(self.topic_list)
            row = next(
                (index for index, topic in enumerate(matches) if topic.id == current_id),
                0,
            )
            self.topic_list.setCurrentRow(row)
        else:
            self.topic_pages.setCurrentWidget(self.empty_label)
            self.empty_label.setText(
                f'No help topics match "{query.strip()}".\n'
                "Try different words, or clear the search to see every topic."
            )
            self.topic_title.setText("No results")
            self.viewer.setPlainText(
                "No help topics match your search. "
                "Clear the search box to see every topic again."
            )

    def _show_topic(self, item: QListWidgetItem | None) -> None:
        if item is None:
            return
        topic_id = item.data(Qt.ItemDataRole.UserRole)
        topic = next((topic for topic in self.topics if topic.id == topic_id), None)
        if topic is None:
            return
        self.topic_title.setText(topic.title)
        self.viewer.setMarkdown(topic.body.replace("{version}", __version__))
        self.viewer.verticalScrollBar().setValue(0)
