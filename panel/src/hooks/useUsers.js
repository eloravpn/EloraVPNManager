import { useCallback, useState } from 'react';
import { getFullUser } from 'services/usersService';

const useUsers = () => {
  const [isLoading, setIsLoading] = useState(false);
  const [user, setUser] = useState(false);
  const getUser = useCallback(async (userID) => {
    setIsLoading(true);
    try {
      const user = await getFullUser(userID);
      setUser(user);
      setIsLoading(false);
    } catch (err) {
      console.log(err);
      setIsLoading(false);
    }
  }, []);

  return { user, getUser, isLoading, setUser };
};

export default useUsers;
