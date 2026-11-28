import { definePlugin } from '@decky/api';
import { staticClasses } from '@decky/ui';
import { FaUserFriends } from 'react-icons/fa';
import { Panel } from './components/Panel.tsx';
import { registerLifecycle } from './lifecycle.ts';
import { refreshOverview } from './store.ts';
import { strings } from './strings.ts';

export default definePlugin(() => {
  const unregister = registerLifecycle();
  // Load the overview now: the launch interceptor decides from it without waiting.
  void refreshOverview();
  return {
    content: <Panel />,
    icon: <FaUserFriends />,
    name: strings.pluginName,
    onDismount() {
      unregister();
    },
    titleView: <div className={staticClasses.Title}>{strings.pluginName}</div>
  };
});
