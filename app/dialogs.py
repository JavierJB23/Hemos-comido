"""Spanish buttons for application-owned Qt dialogs, independent of OS locale."""
from PySide6.QtWidgets import QMessageBox as QtMessageBox, QInputDialog as QtInputDialog, QLineEdit


class QMessageBox(QtMessageBox):
    @classmethod
    def _localized(cls, parent, title, text, icon, buttons, default):
        dialog = cls(icon, title, text, buttons, parent)
        B = cls.StandardButton
        labels = {B.Ok: 'Aceptar', B.Yes: 'Sí', B.No: 'No', B.Cancel: 'Cancelar',
                  B.Close: 'Cerrar', B.Save: 'Guardar', B.Discard: 'Descartar',
                  B.Retry: 'Reintentar', B.Abort: 'Abortar', B.Ignore: 'Ignorar',
                  B.Open: 'Abrir', B.Reset: 'Restablecer', B.Apply: 'Aplicar',
                  B.Help: 'Ayuda', B.SaveAll: 'Guardar todo', B.YesToAll: 'Sí a todo',
                  B.NoToAll: 'No a todo', B.RestoreDefaults: 'Restaurar valores'}
        for standard, label in labels.items():
            button = dialog.button(standard)
            if button is not None:
                button.setText(label)
        if default == B.NoButton:
            if buttons & B.No:
                default = B.No
            elif buttons & B.Cancel:
                default = B.Cancel
        if default != B.NoButton:
            dialog.setDefaultButton(default)
        for safe in (B.Cancel, B.No, B.Close):
            if buttons & safe:
                dialog.setEscapeButton(safe)
                break
        return B(dialog.exec())

    @classmethod
    def question(cls, parent, title, text, buttons=QtMessageBox.StandardButton.Yes | QtMessageBox.StandardButton.No,
                 defaultButton=QtMessageBox.StandardButton.NoButton):
        return cls._localized(parent, title, text, cls.Icon.Question, buttons, defaultButton)

    @classmethod
    def information(cls, parent, title, text, buttons=QtMessageBox.StandardButton.Ok,
                    defaultButton=QtMessageBox.StandardButton.NoButton):
        return cls._localized(parent, title, text, cls.Icon.Information, buttons, defaultButton)

    @classmethod
    def warning(cls, parent, title, text, buttons=QtMessageBox.StandardButton.Ok,
                defaultButton=QtMessageBox.StandardButton.NoButton):
        return cls._localized(parent, title, text, cls.Icon.Warning, buttons, defaultButton)

    @classmethod
    def critical(cls, parent, title, text, buttons=QtMessageBox.StandardButton.Ok,
                 defaultButton=QtMessageBox.StandardButton.NoButton):
        return cls._localized(parent, title, text, cls.Icon.Critical, buttons, defaultButton)


class QInputDialog(QtInputDialog):
    @classmethod
    def getText(cls, parent, title, label, echo=QLineEdit.EchoMode.Normal, text=''):
        dialog = cls(parent)
        dialog.setWindowTitle(title)
        dialog.setLabelText(label)
        dialog.setTextEchoMode(echo)
        dialog.setTextValue(text)
        dialog.setOkButtonText('Aceptar')
        dialog.setCancelButtonText('Cancelar')
        accepted = bool(dialog.exec())
        return (dialog.textValue() if accepted else '', accepted)
