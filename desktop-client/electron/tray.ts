import { Tray, Menu, nativeImage, BrowserWindow } from 'electron';
import * as fs from 'fs';
import * as path from 'path';

let tray: Tray | null = null;

function loadSafeIcon(filename: string) {
  const candidates = [
    path.join(__dirname, `../../public/assets/icons/${filename}`),
    path.join(__dirname, `../renderer/assets/icons/${filename}`),
  ];
  for (const candidate of candidates) {
    if (fs.existsSync(candidate)) {
      const img = nativeImage.createFromPath(candidate);
      if (!img.isEmpty()) return img;
    }
  }
  return nativeImage.createEmpty();
}

export function setupTray(mainWindow: BrowserWindow) {
  const icon = loadSafeIcon('tray-icon.png');
  tray = new Tray(icon);

  const contextMenu = Menu.buildFromTemplate([
    {
      label: 'Show Aether',
      click: () => {
        mainWindow.show();
      },
    },
    {
      label: 'Start Listening',
      click: () => {
        mainWindow.webContents.send('toggle-recording');
      },
    },
    { type: 'separator' },
    {
      label: 'Settings',
      click: () => {
        mainWindow.show();
        mainWindow.webContents.send('open-settings');
      },
    },
    { type: 'separator' },
    {
      label: 'Quit',
      click: () => {
        mainWindow.destroy();
      },
    },
  ]);

  tray.setToolTip('Aether AI Assistant');
  tray.setContextMenu(contextMenu);

  tray.on('click', () => {
    mainWindow.show();
  });

  return tray;
}

export function updateTrayIcon(_status: 'idle' | 'listening' | 'speaking') {
  if (!tray) return;
  const icon = loadSafeIcon('tray-icon.png');
  if (!icon.isEmpty()) {
    tray.setImage(icon);
  }
}
