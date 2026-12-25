import { Navigate } from 'react-router-dom';
import useMe from 'hooks/useMe';
import { visiblePages } from 'layout/MenuConfig';

const StartPage = () => {
  const { role, start_page } = useMe();
  const page = visiblePages(role).some((item) => item.page === start_page)
    ? start_page
    : 'dashboard';
  return <Navigate to={`/${page}`} replace />;
};

export default StartPage;
