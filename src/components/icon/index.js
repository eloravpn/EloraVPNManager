import { MaterialIcon } from './styled';
const Icon = ({ children, size, color = 'primary', onClick }) => {
  const handleClick = (e) => {
    if (onClick) onClick(e);
  };

  return (
    <MaterialIcon
      onClick={handleClick}
      className="material-icons text-center "
      color={color}
      size={size}
      // Ligature icons render their name as text ("bar_chart"); hide it from assistive tech
      // unless the icon is itself the clickable control.
      aria-hidden={onClick ? undefined : true}
    >
      {children || 'help_outline'}
    </MaterialIcon>
  );
};

export default Icon;
