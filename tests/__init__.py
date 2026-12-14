"""Tests read NSApp (e.g. the hotkey tap checks the key window), so create it once."""
import AppKit

AppKit.NSApplication.sharedApplication()
