import { definePlugin, routerHook } from '@decky/api';
import { staticClasses } from '@decky/ui';
import { FaUserFriends } from 'react-icons/fa';
import {
  AVATAR_ROUTE,
  AvatarPickerPage
} from './components/AvatarPickerPage.tsx';
import { Panel } from './components/Panel.tsx';
import { initLocale } from './i18n.ts';
import { registerLifecycle } from './lifecycle.ts';
import { m } from './paraglide/messages.js';
import { refreshOverview } from './store.ts';

export default definePlugin(() => {
  // Steam's language decides the catalogue; set before any Hotseat UI renders.
  void initLocale();
  const unregister = registerLifecycle();
  // Load the overview now: the launch interceptor decides from it without waiting.
  void refreshOverview();
  routerHook.addRoute(AVATAR_ROUTE, AvatarPickerPage, { exact: true });
  return {
    content: <Panel />,
    icon: <FaUserFriends />,
    name: 'Hotseat',
    onDismount() {
      unregister();
      routerHook.removeRoute(AVATAR_ROUTE);
    },
    titleView: <div className={staticClasses.Title}>{m.pluginName()}</div>
  };
});
