// A profile's picture: its Steam avatar, or its coloured initial.
import type { Profile } from '../schemas.ts';

// Shared with the picker's tile, so tile and picture have the same corners.
export const AVATAR_RADIUS_PX = 6;

type Props = {
  /** Accessible name. Leave empty when the profile's name is shown next to the picture. */
  alt?: string;
  profile: Pick<Profile, 'avatar' | 'color' | 'name'>;
  size: number;
};

export const Avatar = ({ alt = '', profile, size }: Props) => {
  const box = { borderRadius: AVATAR_RADIUS_PX, height: size, width: size };
  if (profile.avatar !== '') {
    return (
      <img
        alt={alt}
        src={profile.avatar}
        style={{ ...box, display: 'block', objectFit: 'cover' }}
      />
    );
  }
  return (
    <div
      aria-hidden={alt === ''}
      aria-label={alt === '' ? undefined : alt}
      role={alt === '' ? undefined : 'img'}
      style={{
        ...box,
        alignItems: 'center',
        background: profile.color,
        color: 'white',
        display: 'flex',
        fontSize: Math.round(size * 0.45),
        fontWeight: 600,
        justifyContent: 'center'
      }}
    >
      {(profile.name.trim()[0] ?? '?').toUpperCase()}
    </div>
  );
};
